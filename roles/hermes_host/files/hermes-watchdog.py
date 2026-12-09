#!/usr/bin/python3
"""hermes-watchdog: rerun a Hermes cron job once when its run went wrong.

Runs as root from a LaunchDaemon, outside both agents, every few minutes. For
each agent it reads ~/.hermes/logs/agent.log (and its rotations) plus
errors.log, rebuilds the cron runs that finished since the last pass, and flags
a run that shows any of:

  terminal   the terminal/file requirements check failed or did not answer
  circuit    an MCP server's circuit breaker tripped ("rejected the last N calls")
  blocked    a tool call was refused by the command classifier ("BLOCKED:")
  guardrail  the turn ended on a guardrail halt

A run's own status cannot be used: Hermes logs "completed successfully" and
stores last_status ok for a run that lost its terminal and posted "Digest
broken". Only the log shows it.

A flagged job is rerun ONCE per day, as its agent, with `hermes cron run` (which
is synchronous), and the log is read again for that rerun. The result goes to an
Uptime Kuma push monitor: up with a short summary, or down while any job's
retry has also failed. A failure stays open (down on every pass) until that job
next runs clean, scheduled or by hand, or until the day ends.

Never writes to the agents' files. Python 3.9 (the Command Line Tools'
/usr/bin/python3), standard library only. No secrets in this file: the push
URL is read from a root-only file the role places from 1Password.
"""
import argparse
import datetime as dt
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

LINE = re.compile(
    r"^(?P<ts>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d{3} (?P<level>[A-Z]+) "
    r"(?:\[(?P<sess>[^\]]+)\] )?(?P<logger>[\w.]+): (?P<msg>.*)$")
START = re.compile(r"^Running job '(?P<name>.*)' \(ID: (?P<id>[0-9a-f]+)\)$")
TURN = re.compile(r"^conversation turn: session=(?P<sess>\S+) .*\bplatform=cron\b")
END_OK = re.compile(r"^Job '(?P<name>.*)' completed successfully$")
END_FAIL = re.compile(r"^Job '(?P<name>.*)' failed: ")

# (kind, logger, pattern). Checked against every line attributed to a run.
MARKERS = [
    ("terminal", "tools.terminal_tool", re.compile(r"^Terminal requirements check failed: (?P<detail>.*)")),
    ("terminal", "tools.terminal_tool", re.compile(r"^(?P<detail>Docker is installed but the Docker daemon is not running.*)")),
    ("terminal", "tools.registry", re.compile(
        r"^check_fn (?P<detail>(?:check_terminal_requirements|_check_file_reqs) "
        r"(?:did not answer|raised|returned False)\b.*?);")),
    ("circuit", None, re.compile(r"(?P<detail>MCP server '[^']+' rejected the last \d+ calls)")),
    ("blocked", None, re.compile(r'"error": "(?P<detail>BLOCKED: [^"]{0,80})')),
    ("guardrail", "agent.conversation_loop", re.compile(r"^Turn ended: reason=(?P<detail>guardrail_halt)\b")),
]

TS_FMT = "%Y-%m-%d %H:%M:%S"


def now():
    return dt.datetime.now().replace(microsecond=0)


def parse_ts(s):
    return dt.datetime.strptime(s, TS_FMT)


class Log:
    def __init__(self, path):
        self.path = path

    def write(self, text):
        line = "%s %s\n" % (now().isoformat(), text)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(line)
        if sys.stdout.isatty():
            sys.stdout.write(line)


def log_files(logs_dir):
    """agent.log and errors.log with their rotations, oldest first."""
    out = []
    for base in ("agent.log", "errors.log"):
        rotated = sorted(glob.glob(os.path.join(logs_dir, base + ".[0-9]*")),
                         key=lambda p: int(p.rsplit(".", 1)[1]) if p.rsplit(".", 1)[1].isdigit() else 0,
                         reverse=True)
        out.extend(rotated)
        if os.path.exists(os.path.join(logs_dir, base)):
            out.append(os.path.join(logs_dir, base))
    return out


def read_lines(logs_dir, since):
    """Parsed log lines at or after `since`, agent.log first, errors.log lines
    added only where agent.log does not already hold the identical line."""
    seen, rows = set(), []
    for path in log_files(logs_dir):
        is_err = os.path.basename(path).startswith("errors.log")
        try:
            with open(path, "r", errors="replace") as f:
                for raw in f:
                    m = LINE.match(raw.rstrip("\n"))
                    if not m:
                        continue
                    ts = parse_ts(m.group("ts"))
                    if ts < since:
                        continue
                    key = raw.rstrip("\n")
                    if is_err and key in seen:
                        continue
                    seen.add(key)
                    rows.append((ts, m.group("level"), m.group("sess"), m.group("logger"), m.group("msg")))
        except OSError:
            continue
    rows.sort(key=lambda r: r[0])  # stable: file order kept within a second
    return rows


def build_runs(rows):
    """Cron runs found in `rows`, each with the markers attributed to it.

    A run starts at "Running job" and ends at "completed successfully" or
    "failed". Lines tagged with a session belong to the run bound to that
    session (bound by its platform=cron turn line). Untagged marker lines, such
    as the terminal check that runs before the turn starts, belong to every run
    open at that moment."""
    runs, open_runs, by_sess = [], [], {}
    for ts, level, sess, logger, msg in rows:
        if logger == "cron.scheduler":
            m = START.match(msg)
            if m:
                r = {"name": m.group("name"), "id": m.group("id"), "start": ts, "end": None,
                     "outcome": None, "session": None, "flags": []}
                runs.append(r)
                open_runs.append(r)
                continue
            m = END_OK.match(msg) or END_FAIL.match(msg)
            if m:
                for r in reversed(open_runs):
                    if r["name"] == m.group("name"):
                        r["end"] = ts
                        r["outcome"] = "ok" if msg.endswith("completed successfully") else "failed"
                        open_runs.remove(r)
                        break
                continue
        if logger == "agent.turn_context":
            m = TURN.match(msg)
            if m:
                for r in reversed(open_runs):
                    if r["session"] is None:
                        r["session"] = m.group("sess")
                        by_sess[r["session"]] = r
                        break
                continue
        for kind, want_logger, pat in MARKERS:
            if want_logger and logger != want_logger:
                continue
            m = pat.search(msg)
            if not m:
                continue
            flag = {"kind": kind, "ts": ts.strftime(TS_FMT), "detail": m.group("detail")[:120]}
            targets = [by_sess[sess]] if sess and sess in by_sess else ([] if sess else list(open_runs))
            for r in targets:
                if r["end"] is None:
                    r["flags"].append(flag)
            break
    return runs


def run_key(agent, run):
    return "%s|%s|%s" % (agent, run["id"], run["start"].strftime(TS_FMT))


def reason(run):
    if run["outcome"] == "failed":
        lead = "job failed"
    else:
        lead = None
    kinds = []
    for f in run["flags"]:
        if f["kind"] not in kinds:
            kinds.append(f["kind"])
    parts = ([lead] if lead else []) + ["%s (%s)" % (k, next(f["detail"] for f in run["flags"] if f["kind"] == k))
                                         for k in kinds]
    return "; ".join(parts)


def is_bad(run):
    return bool(run["flags"]) or run["outcome"] == "failed"


def job_record(home, job_id):
    try:
        with open(os.path.join(home, ".hermes", "cron", "jobs.json")) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    jobs = data["jobs"] if isinstance(data, dict) else data
    return next((j for j in jobs if j.get("id") == job_id), None)


def rerun(agent, job_id, timeout_s, log):
    """`sudo -iu <user> [env K=V ...] <hermes> cron run <id>`, synchronous.
    Returns (started_at, exit_code_or_None)."""
    cmd = ["/usr/bin/sudo", "-iu", agent["user"]]
    if agent.get("env"):
        cmd += ["/usr/bin/env"] + ["%s=%s" % kv for kv in sorted(agent["env"].items())]
    cmd += [agent["hermes"], "cron", "run", job_id]
    started = now()
    log.write("rerun %s %s: %s" % (agent["name"], job_id, " ".join(cmd)))
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout_s)
        tail = p.stdout.decode(errors="replace").strip().splitlines()[-3:]
        log.write("rerun %s %s: exit %d: %s" % (agent["name"], job_id, p.returncode, " | ".join(tail)))
        return started, p.returncode
    except subprocess.TimeoutExpired:
        log.write("rerun %s %s: timed out after %ds" % (agent["name"], job_id, timeout_s))
        return started, None


def push(url_file, status, msg, log, dry):
    msg = msg[:250]
    if dry:
        log.write("push (dry run) status=%s msg=%s" % (status, msg))
        return
    try:
        with open(url_file) as f:
            base = f.read().strip()
    except OSError as e:
        log.write("push skipped: cannot read push URL file: %s" % e)
        return
    parts = urllib.parse.urlsplit(base)
    query = urllib.parse.urlencode({"status": status, "msg": msg, "ping": ""})
    url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            body = resp.read(200).decode(errors="replace")
        log.write("push status=%s msg=%s -> %s" % (status, msg, body))
    except Exception as e:  # report, never crash the pass
        log.write("push status=%s failed: %s" % (status, e))


def load_state(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--since", help="'YYYY-MM-DD HH:MM': look back to here instead of the last pass")
    ap.add_argument("--logs-root", help="test: read <dir>/<agent>/ instead of each agent's ~/.hermes/logs")
    ap.add_argument("--state", help="test: use this state file instead of the configured one")
    ap.add_argument("--simulate-rerun", choices=["ok", "fail"],
                    help="test: do not run anything; pretend the rerun came back clean or flagged")
    ap.add_argument("--dry-run", action="store_true", help="no rerun, no push, state not saved")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    with open(args.config) as f:
        cfg = json.load(f)
    log = Log(cfg["log_file"])
    state_path = args.state or cfg["state_file"]

    lock = open(state_path + ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.write("another pass is running; exiting")
        return 0

    state = load_state(state_path)
    state.setdefault("handled", {})
    state.setdefault("retried", {})
    state.setdefault("open", {})
    t0 = now()
    today = t0.date().isoformat()
    lookback = dt.timedelta(minutes=cfg.get("lookback_minutes", 90))
    if args.since:
        since = dt.datetime.strptime(args.since, "%Y-%m-%d %H:%M")
    elif state.get("last_pass"):
        since = parse_ts(state["last_pass"]) - lookback
    else:
        since = t0 - lookback
    timeout_s = int(cfg.get("rerun_timeout_minutes", 30)) * 60
    summary = {"clean": [], "fixed": [], "failed": [], "pending": 0}

    for agent in cfg["agents"]:
        logs_dir = (os.path.join(args.logs_root, agent["name"]) if args.logs_root
                    else os.path.join(agent["home"], ".hermes", "logs"))
        runs = build_runs(read_lines(logs_dir, since))
        for run in runs:
            if run["start"] < since:
                continue
            if run["end"] is None:
                summary["pending"] += 1
                continue
            key = run_key(agent["name"], run)
            if key in state["handled"]:
                continue
            job_key = "%s|%s" % (agent["name"], run["id"])
            label = "%s/%s" % (agent["name"], run["name"])
            if not is_bad(run):
                state["handled"][key] = today
                summary["clean"].append(label)
                if job_key in state["open"]:
                    log.write("%s ran clean at %s; closing its open failure" % (label, run["start"]))
                    del state["open"][job_key]
                continue

            why = reason(run)
            log.write("%s run at %s flagged: %s" % (label, run["start"], why))
            state["handled"][key] = today
            job = job_record(agent["home"], run["id"]) if not args.logs_root else {"enabled": True}
            if job is None or not job.get("enabled", True) or job.get("state") == "paused":
                log.write("%s: not rerun (job missing, disabled or paused)" % label)
                state["open"][job_key] = {"label": label, "reason": why + "; not rerun: job paused or gone",
                                          "since": run["start"].strftime(TS_FMT), "day": today}
                summary["failed"].append(label)
                continue
            if state["retried"].get(job_key) == today:
                log.write("%s: already retried today; not rerun again" % label)
                state["open"][job_key] = {"label": label, "reason": why + "; already retried today",
                                          "since": run["start"].strftime(TS_FMT), "day": today}
                summary["failed"].append(label)
                continue
            if args.dry_run:
                log.write("%s: would rerun (dry run)" % label)
                continue

            state["retried"][job_key] = today
            save_state(state_path, state)  # a crash mid-rerun must not lead to a second rerun
            if args.simulate_rerun:
                log.write("%s: rerun simulated as %s" % (label, args.simulate_rerun))
                second = {"flags": [] if args.simulate_rerun == "ok" else
                          [{"kind": "terminal", "ts": "", "detail": "simulated"}], "outcome": "ok", "end": now()}
                code = 0
            else:
                started, code = rerun(agent, run["id"], timeout_s, log)
                later = [r for r in build_runs(read_lines(logs_dir, started - dt.timedelta(seconds=5)))
                         if r["id"] == run["id"] and r["start"] >= started - dt.timedelta(seconds=5)]
                second = later[-1] if later else None
                if second is not None and second["end"] is not None:
                    state["handled"][run_key(agent["name"], second)] = today
            if second is None or second["end"] is None or code != 0 or is_bad(second):
                why2 = ("rerun not found in the log" if second is None else
                        "rerun did not finish" if second["end"] is None or code is None else
                        reason(second) if is_bad(second) else "hermes cron run exited %s" % code)
                log.write("%s: RETRY FAILED: %s" % (label, why2))
                state["open"][job_key] = {"label": label, "reason": "%s; retry: %s" % (why, why2),
                                          "since": run["start"].strftime(TS_FMT), "day": today}
                summary["failed"].append(label)
            else:
                log.write("%s: retry ran clean" % label)
                state["open"].pop(job_key, None)
                summary["fixed"].append(label)

    # Housekeeping: handled keys for 3 days, retry marks for today only, open
    # failures for the day they were opened (a weekly job must not hold Kuma
    # down for a week; the next day starts up unless something fails again).
    for job_key, v in list(state["open"].items()):
        if v.get("day", v["since"][:10]) != today:
            log.write("%s: open failure from %s closed at day rollover" % (v["label"], v.get("day", v["since"][:10])))
            del state["open"][job_key]
    cutoff = (t0.date() - dt.timedelta(days=3)).isoformat()
    state["handled"] = {k: v for k, v in state["handled"].items() if v >= cutoff}
    state["retried"] = {k: v for k, v in state["retried"].items() if v == today}
    state["last_pass"] = t0.strftime(TS_FMT)

    if state["open"]:
        status = "down"
        msg = "; ".join("%s: %s (since %s)" % (v["label"], v["reason"], v["since"])
                        for v in state["open"].values())
    else:
        status = "up"
        bits = []
        if summary["clean"]:
            bits.append("%d clean" % len(summary["clean"]))
        if summary["fixed"]:
            bits.append("fixed by retry: " + ", ".join(summary["fixed"]))
        if summary["pending"]:
            bits.append("%d still running" % summary["pending"])
        msg = "ok: " + (", ".join(bits) if bits else "no runs since last pass")
    if not args.no_push:
        push(cfg["push_url_file"], status, msg, log, args.dry_run)
    log.write("pass since %s: %s; %s" % (since.strftime(TS_FMT), status, msg))
    if not args.dry_run:
        save_state(state_path, state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
