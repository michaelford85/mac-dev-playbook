---
name: titan-manor-homelab
description: Operating facts for the Titan Manor homelab (infra01, Uptime Kuma monitors, Docker containers, backups, schedules). Load before answering any question about homelab health, outages, monitors, containers or disk, and before interpreting hermes-ro command output.
version: 1.5.1
metadata:
  hermes:
    tags: [homelab, infra01, uptime-kuma]
---

# Titan Manor homelab: operating facts

## Access
- You reach infra01 only as `ssh infra01 <command>` (account hermes-ro, read-only). `ssh infra01 help` lists the allowed command names. Commands take no arguments.
- You have no write, restart or cleanup commands and must never try to work around that. When something needs fixing, name the exact command for a human to run on infra01.
- If a command fails or is denied, report that as a finding; don't guess the missing data.
- State only what a command showed or this skill says. Anything else (durations, redundancy, causes) is an assumption: label it as one.

## Expected events (times America/Chicago)
- Mondays ~02:30: the weekly homelab-backup job stops Jellyfin to back up its config. "Jellyfin Container Monitor" and "Jellyfin HTTP" go DOWN for 2-3 minutes, then recover. An Uptime Kuma maintenance window (Mondays 02:25-02:45) covers this, so from 2026-11-30 these show as MAINTENANCE.
- Daily ~07:00: the primary Pi-hole on infra01 runs its gravity update. The `pihole` container restarts twice during the run (before the update, and after the query database is flushed). A Pi-hole uptime of a few hours in the morning is normal.
- Daily ~06:00: the same update runs against the backup Pi-hole (a Raspberry Pi Zero 2 W on Wi-Fi). It is skipped when that Pi is unreachable.
- The gravity updates are systemd units on infra01: `pihole-update-pihole_server` (06:00) updates the BACKUP Pi-hole; `pihole-update-pihole2_server` (07:00) updates the PRIMARY. A failed `pihole_server` unit does not affect primary DNS. A failed unit means that run's update did not finish; the Pi-hole keeps serving with its previous lists. Report which Pi-hole it was by unit name, not by the timing of container restarts.
- Nightly: `rclone-media-backup` runs and exits. "Exited (0)" between runs is normal; any non-zero exit code is a problem.
- Daily ~08:00: a push feeds the "Config Backup Freshness" monitor. After an Uptime Kuma restart this monitor can be missing from `monitors` until the next push.
- Scheduled jobs of your own: morning-digest daily 07:30, release-watch Mondays 07:45.

## Known-normal
- `code-server` runs on infra01 natively, as a host service on port 60653, not in Docker. It never appears in `containers`, `image-drift` or any compose project, and its old Docker project was archived on 2026-12-02. None of your commands can see it, so never report it as missing, down or "not on infra01".
- Containers that show "Up" with no health status are fine.
- Both Pi-holes wipe their query history on every daily update (intentional), so their dashboards and query counts only cover the time since that morning's run.
- Monitor naming: "Pihole DNS" and "Pihole HTTP" watch the BACKUP Pi-hole (Pi Zero 2 W); "Pihole2 ..." monitors watch the PRIMARY Pi-hole on infra01. The backup is occasionally unreachable on Wi-Fi; when it is, say it's the backup and that primary DNS is unaffected (check the Pihole2 monitors).

## Reading the commands
- `uptime`: infra01's own clock, then uptime as a DURATION, then load. The duration is the fact: report it as a duration. There is no `uptime -s` here, because the hermes-ro commands take no arguments. To turn it into a boot timestamp you must convert: take the clock time from that same output, convert to UTC, subtract the duration, convert back to America/Chicago. Subtracting on the wall clock is wrong by a whole hour whenever the uptime SPANS a DST change (2026: forward 8 Mar, back 1 Nov): an hour too early when it spans the November fall-back, an hour too late when it spans the March one, exact when it spans neither. The date usually survives that error; the time of day does not. Say a boot time is computed, and never claim it is accurate to the minute.
- `monitors`: current status only, from Kuma's live metrics. A monitor appears only after a heartbeat in the current Kuma process.
- `monitor-inventory`: every configured monitor, including paused ones. Compare it with `monitors` by exact name to find monitors missing from live status.
- `monitor-events`: status changes for the last 7 days, newest first. MAINTENANCE entries are planned, not outages.
- `image-drift`: two lists (declared images per compose project, then running containers). Compare them by IMAGE, not by name.
- `container-logs`: log file SIZES only, not contents. You cannot see log contents, exit codes or OOM kills.
- Disk: Docker on infra01 uses the containerd image store, so image bytes are under /var/lib/containerd and `disk-usage` won't attribute them to Docker; use `docker-df`. Only report reclaimable space a command actually shows. When root is tight, check `lvm`: if the volume group has unallocated space, extending the logical volume is usually the better fix than deleting files.

## Job state
- Scheduled jobs keep their state in files under /state (for example /state/release-watch.json). Read and write only the file your job names; don't keep job state in memory.
- /state/hermes-installed.json is written on the Mac mini every 5 minutes, from each agent's own Hermes checkout. It is read-only to you: read it with `cat /state/hermes-installed.json` and never write it.

## Release watch (Mondays 07:45)
- Hermes Agent: compare its latest stable release with the version installed on each agent, from /state/hermes-installed.json, never from /state/release-watch.json or an earlier report. Write it as "installed <version>, latest <version>", naming the agent when the two agents differ, for example "installed 1.0.3 on both agents, latest 1.0.8". If the file is missing, can't be read, or its "checked" time is more than a day old, say so in that line and don't guess the installed version. The file also gives each agent's pinned version: if an agent's installed and pinned versions differ, or its installed version is "unknown", report that as a finding. When the latest is newer than what is installed, the recommended action is always "evaluate, then upgrade through mac-dev-playbook (hermes_version)". Never recommend `hermes update` or Slack's /update.
- The headline count is the number of project bullets that follow it. Write the bullets first, then count them, and never state a number you didn't count. A project with several parts (Pi-hole docker, core and FTL) is one bullet and counts once.
- Things you noticed but can't explain: keep them in /state/release-watch.json under the key "_noticed", as {"<short name>": {"note": "<what you saw, one line>", "reported": "<YYYY-MM-DD>"}}. It is not a project, so it never counts as a release. Report an item only when it isn't there, or when what you see has changed since its note; then update its note and date. If the file has no "_noticed" key yet, start it with {"unifi-docker v10.0.162 date": {"note": "release dated 2025-12-12 on GitHub", "reported": "2026-12-21"}}, which was reported that day. Keep the "_noticed" key when you write the file.
- Items under "Known and deferred" below are never "noticed but can't explain" items.

## Known and deferred
Known and decided, so report each in a few words, never as something you can't explain. In the post they share one line after the project bullets, "Known and deferred: ...", and only the items that apply that week:
- ddns-route53: deliberately pinned to 2.16.1, the v3 migration is parked. Name the newest v3 release when you mention it.
- Hermes Agent: upgrades beyond the pin are evaluated on purpose, never automatic. In a week with a new Hermes release, its project bullet says so and this line doesn't repeat it. In a week without one, while the latest is newer than what is installed, mention it here as "Hermes Agent: installed <version>, latest <version>, upgrade evaluated on purpose".

## Explaining an outage
1. Get the timeline from `monitor-events`.
2. Compare it with "Expected events" above. If it matches, say it was expected and which job caused it.
3. If it doesn't match, say what you can see (timing, which monitors, host uptime, other events at the same time) and what you can't, and name the human commands that would show the cause (for example `docker logs <container>`, `docker inspect <container>`, `journalctl -u docker`).
