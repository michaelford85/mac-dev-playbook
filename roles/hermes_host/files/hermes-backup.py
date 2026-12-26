#!/usr/bin/python3 -I
# Managed by Ansible (hermes_host role, tasks/backup.yml). Edit it in the repo.
"""Nightly encrypted backup of the agents' learned state and one-time authorisations.

A root LaunchDaemon (com.titanmanor.hermes-backup) runs this once a night:

1. For each agent, AS that agent (sudo -n -u), copy the paths in config.json into
   a staging folder outside the agent's home. Plain files are copied; SQLite
   databases are copied with SQLite's online backup API from a read-only
   connection where SQLite allows one, then checked with PRAGMA quick_check. A
   live gateway is never paused, and no file in an agent's home ever ends up
   owned by root.
2. Back the staging tree up with restic, to the NAS over SFTP.
3. Apply retention. On the prune weekday, also prune and check a subset of the
   data.
4. Delete the staging tree and report to an Uptime Kuma push monitor.

It never writes inside an agent's home and never touches a gateway, a job or a
config file. Restoring is manual: hermes-host.md, "Nightly state backup".

Usage:
  hermes-backup.py --config /usr/local/etc/hermes-backup/config.json [--dry-run] [--keep-staging]
  hermes-backup.py stage --home <home> --dest <dir> --paths <rel> [<rel> ...]   (internal)
"""

import argparse
import datetime
import fnmatch
import json
import os
import pwd
import shutil
import sqlite3
import stat
import subprocess
import sys
import urllib.parse
import urllib.request

# Never copied as plain files. Databases are copied through SQLite instead, and
# their sidecars and the lock files mean nothing outside the running process.
SKIP_PATTERNS = ("*.lock", "*.db", "*.db-wal", "*.db-shm", "*.db-journal", "*.sock")
SAFE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"


# --- stage: runs as the agent ------------------------------------------------

def _ignore(directory, names):
    """copytree ignore: skip sockets, FIFOs, devices and SKIP_PATTERNS."""
    skipped = []
    for name in names:
        try:
            mode = os.lstat(os.path.join(directory, name)).st_mode
        except OSError:
            skipped.append(name)
            continue
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
            skipped.append(name)
        elif not stat.S_ISDIR(mode) and any(fnmatch.fnmatch(name, p) for p in SKIP_PATTERNS):
            skipped.append(name)
    return skipped


def _backup_db(src, dst):
    """Consistent copy of a live SQLite database, then a quick_check of the copy.

    Read-only first. A WAL database whose -shm file does not exist yet cannot be
    opened read-only, so fall back to an ordinary connection; it runs as the
    database's owner, so any sidecar SQLite creates is the agent's, exactly as
    if the gateway had opened it.
    """
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        source = sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(src), uri=True, timeout=30)
        source.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.OperationalError:
        source = sqlite3.connect(src, timeout=30)
    try:
        target = sqlite3.connect(dst)
        try:
            source.backup(target)
            result = target.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            target.close()
    finally:
        source.close()
    if result != "ok":
        raise RuntimeError("quick_check on the copy of %s returned %r" % (src, result))


def stage(argv):
    ap = argparse.ArgumentParser(prog="hermes-backup.py stage")
    ap.add_argument("--home", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--paths", nargs="+", required=True)
    args = ap.parse_args(argv)
    os.umask(0o077)

    home = os.path.realpath(args.home)
    report = {"files": 0, "databases": 0, "missing": []}
    for rel in args.paths:
        if os.path.isabs(rel) or ".." in rel.split("/"):
            raise SystemExit("refusing path outside the home: %r" % rel)
        src = os.path.join(home, rel)
        out = os.path.join(args.dest, rel)
        if not os.path.lexists(src):
            report["missing"].append(rel)
            continue
        if os.path.isdir(src) and not os.path.islink(src):
            shutil.copytree(src, out, symlinks=True, ignore=_ignore)
            for root, _dirs, files in os.walk(src):
                for name in files:
                    path = os.path.join(root, name)
                    if fnmatch.fnmatch(name, "*.db") and os.path.isfile(path) and not os.path.islink(path):
                        _backup_db(path, os.path.join(out, os.path.relpath(path, src)))
                        report["databases"] += 1
            for _root, _dirs, files in os.walk(out):
                report["files"] += len(files)
        elif rel.endswith(".db"):
            _backup_db(src, out)
            report["databases"] += 1
            report["files"] += 1
        else:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            shutil.copy2(src, out, follow_symlinks=False)
            report["files"] += 1
    print(json.dumps(report))


# --- main: runs as root --------------------------------------------------------

class Failure(Exception):
    pass


class Log:
    def __init__(self, path):
        self.path = path

    def write(self, msg):
        line = "%s %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(line)


def push(url_file, status, msg, log, dry):
    """Same push as hermes-watchdog.py: the stored URL's query is replaced."""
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
    except Exception as e:  # report, never mask the run's own result
        log.write("push status=%s failed: %s" % (status, e))


def _tail(text, n=3):
    lines = [x for x in (text or "").strip().splitlines() if x.strip()]
    return " | ".join(lines[-n:])


def _clean(staging, state_dir):
    if not staging.startswith(state_dir.rstrip("/") + "/"):
        raise Failure("staging dir %r is not inside %r" % (staging, state_dir))
    if os.path.lexists(staging):
        shutil.rmtree(staging)


def run(cfg, log, dry, keep_staging):
    # Resolved, because /var is a symlink to /private/var on macOS: the path
    # restic stores, and a restore names, then has no symlink in it.
    staging = os.path.realpath(cfg["staging_dir"])
    state_dir = os.path.realpath(cfg["state_dir"])
    _clean(staging, state_dir)
    # 0711: each agent can reach its own folder below, and list nothing.
    os.mkdir(staging, 0o711)
    os.chmod(staging, 0o711)
    script = os.path.realpath(__file__)
    try:
        for agent in cfg["agents"]:
            pw = pwd.getpwnam(agent["user"])
            dest = os.path.join(staging, agent["user"])
            os.mkdir(dest, 0o700)
            os.chown(dest, pw.pw_uid, pw.pw_gid)
            cmd = ["/usr/bin/sudo", "-n", "-u", agent["user"], "-H",
                   "/usr/bin/python3", "-I", script, "stage",
                   "--home", agent["home"], "--dest", dest, "--paths"] + cfg["paths"]
            r = subprocess.run(cmd, cwd="/", env={"PATH": SAFE_PATH}, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, universal_newlines=True, timeout=1800)
            if r.returncode != 0:
                raise Failure("staging %s exited %d: %s" % (agent["name"], r.returncode, _tail(r.stderr)))
            rep = json.loads(r.stdout.strip().splitlines()[-1])
            log.write("staged %s: %d files, %d databases, not present: %s" % (
                agent["name"], rep["files"], rep["databases"], ", ".join(rep["missing"]) or "none"))

        if dry:
            log.write("dry run: staged only, restic not called")
            return "dry run, staged only"

        env = {"PATH": SAFE_PATH, "HOME": "/var/root",
               "RESTIC_REPOSITORY": cfg["repository"],
               "RESTIC_PASSWORD_FILE": cfg["password_file"],
               "RESTIC_CACHE_DIR": cfg["cache_dir"]}
        base = [cfg["restic"], "-o", "sftp.command=" + cfg["sftp_command"]]

        def restic(*args, timeout=3600):
            r = subprocess.run(base + list(args), cwd="/", env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)
            if r.returncode != 0:
                raise Failure("restic %s exited %d: %s" % (args[0], r.returncode, _tail(r.stderr)))
            return r.stdout

        restic("unlock")  # removes stale locks only, never a live one
        out = restic("backup", "--host", cfg["restic_host"], "--tag", "nightly", "--json", staging)
        summary = {}
        for line in out.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if obj.get("message_type") == "summary":
                summary = obj
        snap = (summary.get("snapshot_id") or "?")[:8]
        log.write("snapshot %s: %s files, %s new, %s bytes added" % (
            snap, summary.get("total_files_processed", "?"), summary.get("files_new", "?"),
            summary.get("data_added", "?")))

        keep = cfg["keep"]
        prune_day = datetime.date.today().isoweekday() == cfg["prune_isoweekday"]
        forget = ["forget", "--host", cfg["restic_host"], "--tag", "nightly",
                  "--keep-daily", str(keep["daily"]), "--keep-weekly", str(keep["weekly"]),
                  "--keep-monthly", str(keep["monthly"])]
        restic(*(forget + (["--prune"] if prune_day else [])), timeout=7200)
        if prune_day:
            restic("check", "--read-data-subset=" + cfg["check_subset"], timeout=7200)
            log.write("pruned and checked %s of the data" % cfg["check_subset"])
        return "snapshot %s" % snap
    finally:
        if not keep_staging:
            _clean(staging, state_dir)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "stage":
        stage(sys.argv[2:])
        return 0

    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="stage only: no restic, no push")
    ap.add_argument("--keep-staging", action="store_true",
                    help="leave the staging tree for inspection (it holds plaintext copies)")
    args = ap.parse_args()
    os.umask(0o077)
    if os.geteuid() != 0:
        raise SystemExit("run as root")
    with open(args.config) as f:
        cfg = json.load(f)
    log = Log(cfg["log_file"])
    log.write("start%s" % (" (dry run)" if args.dry_run else ""))
    try:
        msg = run(cfg, log, args.dry_run, args.keep_staging)
    except Exception as e:  # any failure is a down push and a non-zero exit
        log.write("FAILED: %s" % e)
        push(cfg["push_url_file"], "down", "backup failed: %s" % e, log, args.dry_run)
        return 1
    log.write("done: %s" % msg)
    push(cfg["push_url_file"], "up", "OK %s" % msg, log, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
