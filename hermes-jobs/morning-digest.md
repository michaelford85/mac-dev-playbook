# Scheduled job: morning-digest

Hermes keeps its scheduled jobs in `~hermes/.hermes/cron/jobs.json` on the Mac mini.
That file is **not** managed by this playbook — the `hermes_host` role writes only
`~hermes/.hermes/config.yaml` and `~hermes/.hermes/.env`, so an `--tags agent` run
does not overwrite, reset or remove a job. The gateway owns `jobs.json` and rewrites
it after every run, which is also why it should not be edited by hand underneath a
running gateway: to change a job, edit it through Hermes (in Slack, or `hermes cron`
as the `hermes` user) and paste the text below.

This file is the tracked source of truth for the prompt, because the live copy is
not under version control. If you change the job, change this file in the same
commit.

- **Live job:** **byte-identical, verified 2026-12-02.** The job's stored `prompt`
  and the block below are the same 5294 characters, 5376 bytes, sha256
  `17b504b4ce0c1e22` on both sides — no fold, no caveat. It was 5391 characters,
  sha256 `9fa8e8ca676c22d8`, until the code-server bullet went. Synced with
  `hermes cron edit c9f482d726cc --prompt "$(cat ...)"` as the `hermes` user, from a
  file staged on the mini, and read back by slurping the whole of `cron/jobs.json`
  and comparing the field rather than trusting the command's own report.
  `jobs.json` went `12d5c698…` → `442d900a…`; both jobs kept their schedule and
  timezone. **An `--tags agent` run does not do this:** the role writes
  `config.yaml` and `.env`, and the gateway owns `jobs.json`, so a prompt change is
  always a second, separate step.
- **Skill attached, prompt trimmed (2026-12-14, installed 11:39, in sync, exactly).** The job now
  carries `skills: ["titan-manor-homelab"]`, so the scheduler loads the skill's text
  into the run's prompt ahead of the block below (`cron/scheduler_prompt.py`,
  `_load_cron_skill_parts`), with no `skills` toolset. The prompt opens by pointing at
  those facts, and the facts the skill already carries came out: three known-normal
  bullets (the pihole double restart, `rclone-media-backup` at `Exited (0)`, "Up" with
  no health status) and the whole "How to read the storage commands" section
  (containerd image store and `docker-df`, `image-drift` by IMAGE, `container-logs`
  sizes only, no cleanup commands). Every command name, every reporting rule, the
  thresholds and the format stay, and so do two rules the skill does not carry as
  strictly: the `rclone-media-backup` image-drift case, and comparing the monitor lists
  by exact name with no near-matches. One clause was **added**: the skill calls a
  push monitor missing from `monitors` after a Kuma restart expected, and the digest
  must still report it, because that is the case this digest exists to catch.
  Installed with `hermes cron edit c9f482d726cc --prompt "$(cat ...)"` and `--skill
  titan-manor-homelab` as `hermes`; read back out of `jobs.json`, the stored prompt is
  byte-for-byte the block below, **4247 bytes, sha256 `a5f3588dab067519…`** (was 5376
  bytes, `17b504b4ce0c1e22…`). `skills: ["titan-manor-homelab"]`, `enabled_toolsets`
  still `["terminal", "no_mcp"]` -> `['terminal']`, schedule and next run unchanged,
  release-watch untouched. Before installing, both jobs' assembled prompts (skill text
  first, then the job's prompt) were built with the scheduler's own
  `_build_job_prompt`, usage counter stubbed, and passed its injection scanner.
- **Portainer is no longer known-normal (2026-12-14).** It is now a declared compose
  project on infra01 (`~/docker/portainer`, `portainer/portainer-ce:2.45.5`, from
  `titan-manor-ops` 12bdd66), and `ssh infra01 image-drift` lists it under its own
  project with the same image running. The bullet added in 877cb67 is gone from this
  prompt and from the homelab skill (v1.5.0): a running container nothing declares is a
  finding again.
- **Why the code-server bullet went:** on 2026-12-02 the dormant `~/docker/code-server` compose
  project on infra01 was archived to `~/docker/_archived/`, with no container and no
  volumes. `ssh infra01 image-drift` was checked the same day and no longer declares
  it: eleven declared projects, none of them code-server. So the known-normal line
  described a state that no longer exists, and a line telling the agent to ignore
  something it can no longer see is a line that can only mislead later. (The
  `portainer` bullet stayed then; it went on 2026-12-14, above.)
- **The curly quotes are gone.** The earlier copy came in through Slack, which
  converted 4 apostrophes to `U+2019` and 5 pairs of double quotes to `U+201C`/
  `U+201D`, so the two texts could only be called equal with the quotes folded to
  ASCII. Nothing in the prompt depended on their shape, but the comparison needed a
  footnote every time. Passing the text as a file argument never touches a clipboard
  or a message renderer, so there is nothing left to normalise. **Prefer `cron edit`
  over pasting** for any change where the bytes matter — this is the same lesson the
  `lucius/morning-check` job was created under.
- **Job ID:** `c9f482d726cc`, read from the live `cron/jobs.json`.
- **Schedule:** `30 7 * * *`, `America/Chicago`
- **Delivery:** the home channel (`hermes_slack_home_channel` in `hermes.config.yml`)
- **Toolsets:** `enabled_toolsets: ["terminal", "no_mcp"]`, which resolves to
  `['terminal']`. The `no_mcp` sentinel went on 2026-12-08, set through the gateway
  ticket route that `lucius/morning-brief.md` describes and read back from `jobs.json`.
  It changed nothing today, because Alfred has no MCP servers, and it is there for the
  day he gets one: a per-job list that names no server gets every enabled server
  unioned in. Resolved with `_resolve_cron_enabled_toolsets` before (`["terminal"]` →
  `['terminal']`) and after; prompt unchanged (5376 bytes, `17b504b4ce0c1e22`), and
  `config.yaml` and the gateway PID (72615) unchanged too.
- **Commands available:** 16 of the 17 in the `hermes-ro` allow-list, which is created by
  `setup-hermes-ro.sh` in the private `titan-manor-ops` repository, not here. All
  sixteen were confirmed against live `help` on 2026-11-28, as sets rather than by
  eye: the only name `help` returns that the prompt leaves out is `monitor-events`.
  Re-confirm with `ssh infra01 help` after the script changes on a host; the prompt
  below must not name a command that `help` does not list, because the job treats a
  denied command as a broken digest.

## The prompt

```text
You are producing the Titan Manor morning homelab digest. The homelab operating facts above (expected events, known-normal states, how to read each command) apply throughout. Gather data with these read-only commands (they are the only ones available; don't try others):

Health and load:
• ssh infra01 monitors          (Uptime Kuma: every monitor and its status)
• ssh infra01 monitor-inventory (every Uptime Kuma monitor including paused and group monitors, with type, ACTIVE/PAUSED and last heartbeat)
• ssh infra01 containers        (Docker containers: name, state, health)
• ssh infra01 container-stats   (per-container CPU and memory use)
• ssh infra01 failed-units      (failed systemd services)
• ssh infra01 uptime            (load average and time since boot)
• ssh infra01 memory            (memory and swap use)

Capacity:
• ssh infra01 disk              (filesystem usage)
• ssh infra01 disk-usage        (df by space AND inodes, plus the largest directories on /)
• ssh infra01 lvm               (volume groups and logical volumes, with unallocated space in the VG)
• ssh infra01 journal-usage     (one line: disk taken by systemd journals)
• ssh infra01 apt-cache-usage   (one line: disk taken by the apt package cache)

Docker storage:
• ssh infra01 docker-df         (Docker's own accounting: images, containers, volumes, build cache)
• ssh infra01 docker-home-usage (size of each compose project's bind-mounted data)
• ssh infra01 container-logs    (SIZE of each container's json log file, by container ID -- sizes, not log contents)
• ssh infra01 image-drift       (two lists and no verdict: the image each compose project declares, then the name and image of each running container)

Report problems only:

• Any Uptime Kuma monitor that is DOWN, PENDING or MAINTENANCE.
• Any ACTIVE monitor in monitor-inventory, excluding type=group, whose name does not appear in the monitors output at all. Report it as missing from live status and give its last heartbeat from monitor-inventory. This happens after a Kuma restart, when a push monitor has no heartbeat in the new process yet; report it even where the operating facts above call that expected.
• Any PAUSED monitor in monitor-inventory: a paused monitor watches nothing.
• Any ACTIVE monitor whose last heartbeat is "never".
• Any container that is exited, restarting or unhealthy, except the known-normal cases below.
• Any failed systemd unit.
• Any filesystem at or above 85% used.
• Inode use at or above 85% (disk-usage reports inodes separately from space).
• Load average above 4, or available memory under 10%.
• Reclaimable space worth flagging: a journal over 1G, an apt cache over 500M, or a single container log over 100M. Say what a human should run; you have no cleanup commands.
• A declared image with nothing running it, or a running container that no compose project declares (compare the two lists image-drift prints), except the known-normal cases below.
• Any command that fails or is denied (that means the digest itself is broken).

Known-normal, do not report: everything the operating facts above list as expected or known-normal, and also:

• rclone-media-backup absent from the image-drift running list between nightly runs: it is a scheduled job, and that list shows no container state, so absence from it is not a failure. Judge its exit code from containers instead.

How to read the two monitor lists:

• monitors is live status; monitor-inventory is what is configured. Compare them by monitor NAME, exactly as printed -- no reformatting, no guessing at near-matches. A configured monitor missing from the live list is the case this digest exists to catch, so a name you "corrected" would hide it.

Format:

• If nothing needs attention: one line, "All clear: N/M monitors up, N containers running, disk max X%." and nothing else. M is the number of ACTIVE, non-group monitors in monitor-inventory; N is how many of those the monitors output reports UP.
• Otherwise: a one-line headline with the count of issues, then one bullet per issue (what, since when if known, and a suggested first check). No section for things that are fine.
• Keep it short; no preamble or sign-off.
```

## Notes on the thresholds

The numbers above are chosen to sit above the values observed on 2026-11-28, so the
digest does not report the same reclaimable space every morning: journals 456M, apt
cache 140M, largest container log 28M. Lower them if you want earlier warning.

## Not in the prompt

`lvm` shows the root logical volume is a fraction of its volume group, with most of
the group unallocated. For that filesystem the useful human action is usually to
extend the logical volume rather than to delete files. The prompt does not say so,
because it is a local fact that will age; since 2026-12-14 the digest gets it from the
homelab skill instead ("When root is tight, check `lvm`..."), which is where facts that
age belong.

## When the terminal check times out (2026-12-04, 2026-12-07)

**What happened.** On 2026-12-04 and 2026-12-07 the 07:30 run posted "Digest broken: the
`terminal` tool isn't available in this cron run". The log shows why, about six seconds
into each run, before the model saw anything:

```
ERROR tools.terminal_tool: Terminal requirements check failed: Command '['/opt/homebrew/bin/docker', 'version']' timed out after 5 seconds
WARNING tools.registry: check_fn check_terminal_requirements returned False; previously available core tool(s) terminal dropped ...; dependent tools will be unavailable this turn
```

The scheduler still logged `completed successfully`, delivered the post, and stored
`last_status: ok`. **A job's own status cannot tell a broken run from a good one;** only
the log can.

**Where the 5 seconds lives** (installed v0.23.4, read 2026-12-08): two literals, no
config key and no environment variable.

- `tools/terminal_tool_backends.py` `_check_requirements`, the check that decides whether
  the `terminal` and `file` tools exist for a turn:
  `subprocess.run([executable, "version"], ..., timeout=5)`.
- `tools/environments/docker.py` `_ensure_docker_available`, run when a sandbox is created:
  `run_capture([docker_exe, "version"], timeout=5)`.

Both are unchanged in v0.23.6 (where they moved to `terminal_backends/`) and in v1.0.0;
the v0.23.5 and v0.23.6 release notes say nothing about either. The only nearby knob is
`HERMES_DOCKER_BINARY`, which picks the binary, not the timeout.

**Caching, and why a failure is not retried within a run.** `tools/registry.py` caches each
check per gateway process for 30 s. A failure within 60 s of that check's last success is
treated as a flake and the tool stays; a failure with no recent success is honoured, and
the tool list for the turn is built without it. A cron run is one turn, so a failed first
check means the whole run has no terminal. At 07:30 the last success is usually the
previous morning's, so the grace window never applies. All three windows are module
constants, not settings.

**The first probe of a turn is the one that fails.** The `file` tools run the same
`docker version` check. Every timeout since HandBrake started (07:30 on 12-04 and 12-07,
07:45 on 12-07, and three chat turns on 12-04 and 12-05) was the first probe after an idle
spell, and a second probe moments later passed. The digest names only `terminal`, so
its first probe is the terminal one. Release-watch's 12-07 run lost its `file` tools to
the first probe, and the terminal probe that came next passed: it did not recover
partway through.

**Measured 2026-12-08, 09:40–09:55**, as `hermes` with the gateway's `DOCKER_HOST`, `PATH`
and `HOME`, while HandBrake ran at ~650–690% CPU (load 14–21):

| call | time |
|---|---|
| first after ~2 h idle | 2.73 s |
| 5 back-to-back | 0.79–1.25 s |
| 5 at 10 s gaps | 1.38–2.78 s |
| 3 at 60 s gaps | 1.52–2.22 s |
| 2 at 5 min gaps | 1.50–1.52 s |

None of the 16 calls passed 5 s, so the failure was not reproduced in daytime. The Podman
VM explains the gap between back-to-back calls and spaced ones. Its API service is
socket-activated (`podman system service`, no `--time`), so it exits after 5 s idle, and
the next call starts it again inside the VM. The VM itself was idle (load 0.00, no swap).
What makes the first call at 07:30 slower still is **not proven**. The likeliest cause
(an inference) is the long overnight idle: the morning probe is the first call in about
a day, against 2 h for the slowest call measured here.

**Priorities did not fix it.** `krunkit` was at -20 and `gvproxy` at -10 on 12-07, the
second failure. `docker` and the gateway run at 0 against HandBrake's 20.

**Deployed 2026-12-09** (see "When a scheduled run goes wrong" in
[`hermes-host.md`](../hermes-host.md#when-a-scheduled-run-goes-wrong)). First, the VM's
Podman API service now runs with `--time=0`, so no probe has to wait for it to start.
After 11 minutes with no Docker call, the first `docker version` took 0.69 s, compared
with 2.73 s on 2026-12-08. The first morning run after a night idle is still the real test.
Second, the job watchdog reads the log every 5 minutes, reruns a run that lost its
terminal once that day, and reports to Uptime Kuma if the retry fails too. It is the
log, not `last_status`, that tells the watchdog a run went wrong.
