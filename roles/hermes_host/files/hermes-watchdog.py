#!/usr/bin/python3
"""hermes-watchdog: rerun a Hermes cron job once when its run went wrong.

Runs as root from a LaunchDaemon, outside both agents, every few minutes. For
each agent it reads ~/.hermes/logs/agent.log (and its rotations) plus
errors.log, rebuilds the cron runs that finished since the last pass, and
sorts each one into a class:

  rerun    the run was stopped or gutted: Hermes logged it as failed; the
           terminal/file requirements check failed or did not answer and no
           terminal call succeeded after it (Hermes still logs "completed
           successfully" and the job posts "Digest broken" or "couldn't gather
           any data"); or an MCP circuit breaker tripped ("rejected the last N
           calls") and the turn did not end on its own text response
  warn     the run completed, its turn ended on its own text response or a
           guardrail halt, and the post was delivered, but on the way a tool call
           was refused ("BLOCKED:"), a guardrail halted the turn, a circuit
           tripped and the model worked around it, or the terminal check timed
           out and later terminal calls succeeded anyway
  undelivered  the run completed but no "delivered to" line followed it
  blocked_config  Hermes refused the run before dispatch ("BLOCKED by
           pre-dispatch config validation", e.g. no provider credential): no
           LLM call, no "completed" or "failed" line, only that WARNING
  blocked_prompt  Hermes's cron prompt-injection scanner refused the assembled
           prompt ("blocked by prompt-injection scanner"). This happens before
           "Running job" is logged, so that one WARNING is the whole run
  blocked_yaml  Hermes refused the run because the agent's config.yaml does
           not parse ("Job '<id>': refusing to run"). Also before "Running
           job", and the line names the job by ID only
  clean    none of the above

"Completed and delivered" means both scheduler lines for the run: "Job '<name>'
completed successfully" and then "Job '<id>': delivered to <platform>:<chat>",
logged a second or two later. "Failed" is "Job '<name>' failed: ...". A run's
own status alone cannot be used: it is ok for a run that lost its terminal.

A rerun-class job is rerun ONCE per day, as its agent, with `hermes cron run`
(which is synchronous), and the log is read again for that rerun. A warn-class
run is never rerun: its post went out, and a rerun posts a second one. An
undelivered run is not rerun either (Hermes itself declines to resend when a
send may have landed); it is reported as a failure. Nor is a blocked_config,
blocked_prompt or blocked_yaml run: a rerun would be refused the same way (and
a scanner trip may be hostile content). Each is reported as a failure with Hermes's reason.
Hermes may post its own notice of the block (for blocked_config, the first time
only), and that notice's "delivered to" line does not count as a delivery.

The result goes to an Uptime Kuma push monitor, which takes only up or down:
up with a short summary that carries the day's warnings, or down while any
failure is open. A failure stays open (down on every pass) until that job next
completes and delivers, scheduled or by hand, or until the day ends.

Never writes to the agents' files. Python 3.9 (the Command Line Tools'
/usr/bin/python3), standard library only. No secrets in this file: the push
URL is read from a root-only file the role places from 1Password.

Each pass also writes installed_file, when the config names one: every agent's
Hermes release and commit, read from its own checkout as that agent, beside the
release the playbook pins. It goes in Alfred's /state, owned by him and 0644,
so release-watch can compare the latest release with what is installed rather
than with its last report. The jobs' sandboxes cannot run `hermes --version`.
"""
import argparse
import datetime as dt
import fcntl
import glob
import json
import os
import pwd
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

LINE = re.compile(
    r"^(?P<ts>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d{3} (?P<level>[A-Z]+) "
    r"(?:\[(?P<sess>[^\]]+)\] )?(?P<logger>[\w.]+): (?P<msg>.*)$")
START = re.compile(r"^Running job '(?P<name>.*)' \(ID: (?P<id>[0-9a-f]+)\)$")
TURN = re.compile(r"^conversation turn: session=(?P<sess>\S+) .*\bplatform=cron\b")
END_OK = re.compile(r"^Job '(?P<name>.*)' completed successfully$")
END_FAIL = re.compile(r"^Job '(?P<name>.*)' failed: ")
# _blocked_config_result in Hermes cron/scheduler.py: the run ends here, before the agent is built.
# The separator is an em dash; \S{1,3} also takes it as the U+FFFD triple a non-UTF-8 locale reads.
BLOCKED_CONFIG = re.compile(
    r"^Job '(?P<name>.*)' \(ID: (?P<id>[0-9a-f]+)\): BLOCKED by pre-dispatch config validation"
    r" \S{1,3} (?P<detail>.*?)(?: \(no LLM call was made\))?$")
# _prepare_job_prompt in Hermes cron/scheduler.py: logged before "Running job", so it opens and ends a run.
BLOCKED_PROMPT = re.compile(
    r"^Job '(?P<name>.*)' \(ID: (?P<id>[0-9a-f]+)\): blocked by prompt-injection scanner"
    r" \S{1,3} (?P<detail>.*)$")
# _prepare_job_prompt again: config.yaml does not parse. cron/scheduler_prompt.py logs an "unsafe
# provider/base_url pair" refusal through the same logger, but after "Running job" and followed by
# "failed:", so that one is left to END_FAIL.
CONFIG_REFUSED = re.compile(
    r"^Job '(?P<id>[0-9a-f]+)': refusing to run \S{1,3} (?!unsafe provider/base_url pair)(?P<detail>.*)$")
# The InvalidUserConfigError text: where the error is and the parser's own words; the rest is advice.
CONFIG_ERROR = re.compile(r"has a formatting error(?: at (?P<where>[^.]+))?\..*?(?:Details: (?P<details>.*))?$")
DELIVERED = re.compile(r"^Job '(?P<id>[0-9a-f]+)': delivered to ")
DELIVERY_ERR = re.compile(r"^Job '(?P<id>[0-9a-f]+)': (?P<detail>delivery (?:error|warning): .*)")
TURN_END = re.compile(r"^Turn ended: reason=(?P<reason>[a-z_]+)")
TERMINAL_OK = re.compile(r"^tool terminal completed \(")
# How long after "completed successfully" the delivery line may still be on its way.
DELIVERY_GRACE = dt.timedelta(minutes=3)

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

    A run starts at "Running job" and ends at "completed successfully",
    "failed" or "BLOCKED by pre-dispatch config validation" (that last one
    matched by job ID). A "blocked by prompt-injection scanner" line, which
    comes before any "Running job", is a run on its own, and so is a "refusing
    to run" line for an unparseable config.yaml. Lines tagged with a
    session belong to the run bound to that session (bound by its platform=cron
    turn line). Untagged marker lines, such as the terminal check that runs
    before the turn starts, belong to every run open at that moment."""
    runs, open_runs, by_sess = [], [], {}
    for ts, level, sess, logger, msg in rows:
        if logger == "cron.scheduler":
            m = START.match(msg)
            if m:
                r = {"name": m.group("name"), "id": m.group("id"), "start": ts, "end": None,
                     "outcome": None, "session": None, "flags": [], "turn_end": None,
                     "delivered": None, "delivery_error": None, "terminal_ok": [], "blocked": None}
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
            m = BLOCKED_CONFIG.match(msg)
            if m:
                for r in reversed(open_runs):
                    if r["id"] == m.group("id"):
                        r["end"] = ts
                        r["outcome"] = "blocked_config"
                        r["blocked"] = m.group("detail")[:160]
                        open_runs.remove(r)
                        break
                continue
            m = BLOCKED_PROMPT.match(msg)
            if m:
                runs.append({"name": m.group("name"), "id": m.group("id"), "start": ts, "end": ts,
                             "outcome": "blocked_prompt", "session": None, "flags": [], "turn_end": None,
                             "delivered": None, "delivery_error": None, "terminal_ok": [],
                             "blocked": m.group("detail")[:160]})
                continue
            m = CONFIG_REFUSED.match(msg)
            if m:
                detail = m.group("detail")
                e = CONFIG_ERROR.search(detail)
                if e:
                    detail = "formatting error" + (" at " + e.group("where") if e.group("where") else "") + (
                        ": " + e.group("details") if e.group("details") else "")
                # No name in this line: main() takes it from jobs.json.
                runs.append({"name": None, "id": m.group("id"), "start": ts, "end": ts,
                             "outcome": "blocked_yaml", "session": None, "flags": [], "turn_end": None,
                             "delivered": None, "delivery_error": None, "terminal_ok": [],
                             "blocked": detail[:160]})
                continue
            m = DELIVERED.match(msg) or DELIVERY_ERR.match(msg)
            if m:
                # Logged after the run closed, keyed by job ID: the latest closed run of that job.
                for r in reversed(runs):
                    if r["id"] == m.group("id") and r["end"] is not None and r["delivered"] is None:
                        if msg.startswith("Job '%s': delivered to " % r["id"]):
                            r["delivered"] = True
                        else:
                            r["delivery_error"] = m.group("detail")[:120]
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
        if logger == "agent.conversation_loop" and sess and sess in by_sess:
            m = TURN_END.match(msg)
            if m and by_sess[sess]["end"] is None:
                by_sess[sess]["turn_end"] = m.group("reason")
        if logger == "agent.tool_executor" and sess and sess in by_sess and TERMINAL_OK.match(msg):
            if by_sess[sess]["end"] is None:
                by_sess[sess]["terminal_ok"].append(ts)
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


def reason(run, lead=None):
    kinds = []
    for f in run["flags"]:
        if f["kind"] not in kinds:
            kinds.append(f["kind"])
    parts = ([lead] if lead else []) + ["%s (%s)" % (k, next(f["detail"] for f in run["flags"] if f["kind"] == k))
                                         for k in kinds]
    return "; ".join(parts)


BLOCKED_LEADS = {"blocked_config": "blocked before dispatch: ",
                 "blocked_prompt": "blocked by prompt-injection scanner: ",
                 "blocked_yaml": "config.yaml unreadable: "}


def classify(run, at, needs_delivery=True):
    """(class, reason): class is pending, rerun, blocked_config, blocked_prompt, undelivered,
    warn or clean."""
    if run["end"] is None:
        return "pending", ""
    # Before the delivery check: the line that may follow is Hermes's own notice of the block.
    if run.get("outcome") in BLOCKED_LEADS:
        return run["outcome"], reason(run, BLOCKED_LEADS[run["outcome"]] + (run.get("blocked") or "no reason given"))
    kinds = {f["kind"] for f in run["flags"]}
    if run["outcome"] == "failed":
        return "rerun", reason(run, "job failed")
    if "terminal" in kinds:
        first = min((parse_ts(f["ts"]) for f in run["flags"] if f["kind"] == "terminal" and f["ts"]),
                    default=None)
        later = [t for t in run.get("terminal_ok", []) if first is not None and t >= first]
        if not later or (needs_delivery and not run["delivered"]):
            return "rerun", reason(run)
        # The check timed out, but the terminal worked afterwards and the post went
        # out: a rerun would only post the same report twice.
        lead = "terminal check failed, then %d terminal call(s) succeeded" % len(later)
        if kinds == {"terminal"}:
            return "warn", reason(run, lead)
        if "circuit" in kinds and run["turn_end"] != "text_response":
            return "rerun", reason(run, "circuit tripped and the turn ended on %s" % (run["turn_end"] or "no end line"))
        return "warn", reason(run, lead)
    if "circuit" in kinds and run["turn_end"] != "text_response":
        return "rerun", reason(run, "circuit tripped and the turn ended on %s" % (run["turn_end"] or "no end line"))
    if needs_delivery and not run["delivered"]:
        if run["delivery_error"]:
            return "undelivered", reason(run, "not delivered: " + run["delivery_error"])
        if at - run["end"] < DELIVERY_GRACE:
            return "pending", ""
        return "undelivered", reason(run, "completed but no delivery line")
    if kinds:
        return "warn", reason(run)
    return "clean", ""


def needs_delivery(job):
    """A job that delivers nowhere (local output only) has no delivery line to wait for."""
    deliver = (job or {}).get("deliver", "origin")
    return bool(deliver) and str(deliver).split(":")[0] not in ("local", "none")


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


def write_installed(cfg, t0, log):
    """Write each agent's installed Hermes release to cfg["installed_file"]."""
    path = cfg.get("installed_file")
    if not path:
        return
    agents = {}
    for agent in cfg["agents"]:
        repo = os.path.join(agent["home"], ".hermes", "hermes-agent")
        rec = {"pinned": agent.get("pinned", "")}
        try:
            out = []
            for args in (["rev-parse", "HEAD"], ["tag", "--points-at", "HEAD"]):
                p = subprocess.run(["/usr/bin/sudo", "-u", agent["user"], "/usr/bin/git", "-C", repo] + args,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, timeout=30)
                if p.returncode != 0:
                    raise OSError(p.stderr.decode(errors="replace").strip()[:120] or "git exit %d" % p.returncode)
                out.append(p.stdout.decode(errors="replace").split())
            commit = out[0][0][:12]
            releases = [t for t in out[1] if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
            rec["commit"] = commit
            rec["installed"] = releases[0] if releases else "no release tag"
        except (OSError, IndexError, subprocess.TimeoutExpired) as e:
            rec["installed"] = "unknown"
            rec["error"] = str(e)[:120]
            log.write("installed version of %s: %s" % (agent["name"], rec["error"]))
        agents[agent["name"]] = rec
    owner = pwd.getpwnam(cfg["installed_file_owner"])
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with os.fdopen(fd, "w") as f:
        json.dump({"checked": t0.strftime(TS_FMT), "agents": agents}, f, indent=1, sort_keys=True)
        f.write("\n")
    os.chmod(tmp, 0o644)
    os.chown(tmp, owner.pw_uid, owner.pw_gid)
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
    state.setdefault("warned", {})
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
    summary = {"clean": [], "fixed": [], "failed": [], "warned": [], "pending": 0}

    for agent in cfg["agents"]:
        logs_dir = (os.path.join(args.logs_root, agent["name"]) if args.logs_root
                    else os.path.join(agent["home"], ".hermes", "logs"))
        runs = build_runs(read_lines(logs_dir, since))
        for run in runs:
            if run["start"] < since:
                continue
            key = run_key(agent["name"], run)
            if key in state["handled"]:
                continue
            job_key = "%s|%s" % (agent["name"], run["id"])
            job = job_record(agent["home"], run["id"]) if not args.logs_root else {"enabled": True}
            label = "%s/%s" % (agent["name"], run["name"] or (job or {}).get("name") or run["id"])
            cls, why = classify(run, t0, needs_delivery(job))
            if cls == "pending":
                summary["pending"] += 1
                continue
            state["handled"][key] = today
            if cls in ("clean", "warn"):
                if cls == "clean":
                    summary["clean"].append(label)
                else:
                    log.write("%s run at %s completed and delivered with a warning, not rerun: %s"
                              % (label, run["start"], why))
                    state["warned"][job_key] = {"label": label, "reason": why, "day": today,
                                                "at": run["start"].strftime("%H:%M")}
                    summary["warned"].append(label)
                if job_key in state["open"]:
                    log.write("%s completed and delivered at %s; closing its open failure" % (label, run["start"]))
                    del state["open"][job_key]
                continue
            if cls == "undelivered" or cls in BLOCKED_LEADS:
                log.write("%s run at %s flagged: %s; not rerun (%s)"
                          % (label, run["start"], why, "a resend could post twice" if cls == "undelivered"
                             else "Hermes would refuse it the same way"))
                state["open"][job_key] = {"label": label, "reason": why,
                                          "since": run["start"].strftime(TS_FMT), "day": today}
                summary["failed"].append(label)
                continue

            log.write("%s run at %s flagged: %s" % (label, run["start"], why))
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
                          [{"kind": "terminal", "ts": "", "detail": "simulated"}], "outcome": "ok",
                          "end": now(), "turn_end": "text_response", "delivered": True, "delivery_error": None}
                code = 0
                cls2, why2 = classify(second, now(), needs_delivery(job))
            else:
                started, code = rerun(agent, run["id"], timeout_s, log)
                # The delivery line follows `hermes cron run`'s exit by a second or two.
                for _ in range(7):
                    later = [r for r in build_runs(read_lines(logs_dir, started - dt.timedelta(seconds=5)))
                             if r["id"] == run["id"] and r["start"] >= started - dt.timedelta(seconds=5)]
                    second = later[-1] if later else None
                    cls2, why2 = classify(second, now(), needs_delivery(job)) if second else ("missing", "")
                    if cls2 != "pending" or code is None:
                        break
                    time.sleep(10)
                if second is not None and second["end"] is not None:
                    state["handled"][run_key(agent["name"], second)] = today
            if cls2 == "warn":
                state["warned"][job_key] = {"label": label, "reason": "retry: " + why2, "day": today,
                                            "at": second["start"].strftime("%H:%M") if "start" in second else ""}
            if second is None or second["end"] is None or code != 0 or cls2 not in ("clean", "warn"):
                why2 = ("rerun not found in the log" if second is None else
                        "rerun did not finish" if second["end"] is None or code is None else
                        "rerun delivered nothing yet" if cls2 == "pending" else
                        why2 if cls2 in ("rerun", "undelivered") or cls2 in BLOCKED_LEADS else
                        "hermes cron run exited %s" % code)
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
    state["warned"] = {k: v for k, v in state["warned"].items() if v["day"] == today}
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
        if state["warned"]:
            # Kept all day, so the monitor's current message still shows it hours later.
            msg += "; WARNING today (delivered, not rerun): " + "; ".join(
                "%s at %s: %s" % (v["label"], v["at"], v["reason"]) for v in state["warned"].values())
    # Never allowed to cost the pass: a failure here is logged and the push goes on.
    if not args.dry_run and not args.logs_root:
        try:
            write_installed(cfg, t0, log)
        except (OSError, KeyError) as e:
            log.write("installed versions not written: %s" % e)
    if not args.no_push:
        push(cfg["push_url_file"], status, msg, log, args.dry_run)
    log.write("pass since %s: %s; %s" % (since.strftime(TS_FMT), status, msg))
    if not args.dry_run:
        save_state(state_path, state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
