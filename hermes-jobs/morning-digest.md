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

- **Live job:** **this file is one bullet ahead, deliberately, since 2026-11-30.**
  The known-normal bullet about the pihole container said "restarting" in the
  singular; observation on 2026-11-29 showed it restarts twice in each gravity run,
  and the homelab skill was corrected to match. The bullet below now says so, and the
  live job's stored prompt does not — so a digest that reports two restarts as an
  anomaly is possible until the job itself is updated through Hermes. Everything
  below describes the state before that edit:
- **Previously:** **in sync, apart from quote characters.** Pasted to Alfred and
  verified on 2026-11-28 by reading the whole of `cron/jobs.json` back from the mini
  and comparing this job's `prompt` field against the block below. Every word, line
  and bullet matches; all sixteen command lines are present and the old `N/N`
  all-clear format is gone. The one difference is that the live copy has **curly
  quotes**: 4 apostrophes as `U+2019`, and 5 pairs of double quotes as `U+201C`/
  `U+201D`. Something between the clipboard and Slack's stored message converted
  them — the pasted text had none, and Alfred said he stored it as given rather than
  normalising it, which is what he did to the Slack artifacts in `release-watch`.
  So **compare these two texts with curly quotes folded to ASCII and the trailing
  newline ignored**; on that basis they are equal, sha256 `04e261fc840e0bee…`, live
  5239 bytes against 5212 tracked, and the 27-byte difference is exactly the 14
  converted characters at +2 bytes each less the missing final newline. The quotes
  are cosmetic — one of them, the closer of `“Exited (0)“`, even came out as an
  opening quote — and nothing in the prompt depends on their shape. Re-paste only if
  you want the bytes to match too, and expect the same conversion unless macOS smart
  quotes are off.
- **Job ID:** `c9f482d726cc`, read from the live `cron/jobs.json`.
- **Schedule:** `30 7 * * *`, `America/Chicago`
- **Delivery:** the home channel (`hermes_slack_home_channel` in `hermes.config.yml`)
- **Toolsets:** `terminal` only
- **Commands available:** 16 of the 17 in the `hermes-ro` allow-list, which is created by
  `setup-hermes-ro.sh` in the private `titan-manor-ops` repository, not here. All
  sixteen were confirmed against live `help` on 2026-11-28, as sets rather than by
  eye: the only name `help` returns that the prompt leaves out is `monitor-events`.
  Re-confirm with `ssh infra01 help` after the script changes on a host; the prompt
  below must not name a command that `help` does not list, because the job treats a
  denied command as a broken digest.

## The prompt

```text
You are producing the Titan Manor morning homelab digest. Gather data with these read-only commands (they are the only ones available; don't try others):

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
• Any ACTIVE monitor in monitor-inventory, excluding type=group, whose name does not appear in the monitors output at all. Report it as missing from live status and give its last heartbeat from monitor-inventory. This happens after a Kuma restart, when a push monitor has no heartbeat in the new process yet.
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

Known-normal, do not report:

• The pihole container restarting during the ~07:00 gravity update. It restarts TWICE in that run -- once before the update, and again after the query database is flushed -- so two restarts, and a Pi-hole uptime of a few hours in the morning, are both normal. That is the PRIMARY Pi-hole on infra01; the backup Pi-hole is a separate device and is not a container here.
• rclone-media-backup showing "Exited (0)": it is a scheduled job. Exited with a non-zero code IS a problem.
• Containers with no health status: "Up" with no health status is fine.
• code-server declared in image-drift but absent from its running list: it is dormant by design.
• portainer in the image-drift running list with no compose project declaring it: expected, it is not managed by one of the compose projects image-drift scans.
• rclone-media-backup absent from the image-drift running list between nightly runs: it is a scheduled job, and that list shows no container state, so absence from it is not a failure. Judge its exit code from containers instead.

How to read the two monitor lists:

• monitors is live status; monitor-inventory is what is configured. Compare them by monitor NAME, exactly as printed -- no reformatting, no guessing at near-matches. A configured monitor missing from the live list is the case this digest exists to catch, so a name you "corrected" would hide it.

How to read the storage commands:

• Docker on infra01 uses the containerd image store, so image bytes are under /var/lib/containerd, not /var/lib/docker. disk-usage will not attribute them to Docker -- use docker-df for image sizes.
• image-drift does no comparing for you, and you must match the two lists by IMAGE, not by name: a container is often named differently from the compose project that declares it, so matching names invents drift that is not there.
• container-logs gives sizes only. It cannot show you why a container failed.
• You have no cleanup commands and must never attempt one. When space needs reclaiming, name the command for a human to run.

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
extend the logical volume rather than to delete files. Adding a line to that effect
would stop the digest suggesting cleanup when there is unallocated space available;
it is left out for now because it is a local fact that will age.
