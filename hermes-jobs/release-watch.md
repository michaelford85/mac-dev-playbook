# Scheduled job: release-watch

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

- **Live job:** present in `cron/jobs.json` with the schedule and toolsets below,
  read on 2026-11-28. Its prompt text has not been compared line by line; the one
  `image-drift` mention counted in `jobs.json` beyond `morning-digest`'s seven is
  consistent with step 1 of the prompt below, which is corroboration rather than proof.
- **Job ID:** `73405f89aa44`, as reported by Hermes when the job was created.
- **Schedule:** `45 7 * * 1` (Mondays), `America/Chicago`. Confirmed in the live
  `jobs.json`, along with `enabled: true` and a next run of Monday 07:45 at `-06:00`,
  so the Central timezone took rather than being recorded as UTC.
- **Delivery:** the home channel, `#oracle` — its ID is `hermes_slack_chat_id`, a
  `macmini` group var in the gitignored `inventory`, reached through
  `hermes_slack_home_channel` in `hermes.config.yml`. The ID itself is deliberately
  not written here: this repo is public.
- **Commands used:** two, and only two — `ssh infra01 image-drift` and
  `ssh infra01 containers`. Both are in the `hermes-ro` allow-list. Everything else
  this job does is web search and page extraction against public release sources; it
  reaches no host other than `infra01`, and it reads nothing from `infra01` beyond
  those two commands.
- **Toolsets:** `enabled_toolsets: null` in the live `jobs.json`, meaning no per-job
  restriction, so this job gets the gateway's default set less the two disabled
  globally in `hermes.config.yml` (`computer_use`, `desktop_ui`). That is what it
  needs, because steps 3 and 4 depend on web search, page extraction and memory.
  Worth knowing because `morning-digest` is deliberately restricted to
  `["terminal"]`, which is enough for SSH commands and nothing else: if this job is
  ever given that restriction, or starts reporting "nothing new this week" every week
  while releases are obviously shipping, check this field before suspecting the
  release sources. A missing web toolset looks exactly like a quiet week.

## The prompt

Verbatim as sent. The first paragraph is the request that created the job; the job's
own instructions start at *Job instructions:*. When re-pasting into an existing job,
paste from there.

```text
Create a scheduled job named "release-watch" that runs every Monday at 7:45 AM America/Chicago and delivers to #oracle. Confirm the job_id and next run time in Central time when you're done.

Job instructions:

You are producing the Titan Manor weekly release watch.

1. Find what's running on infra01 with `ssh infra01 image-drift` and `ssh infra01 containers` (the only commands to use; don't try others). Note each image and its tag. Some are pinned (e.g. jellyfin/jellyfin:12.4, jacobalberty/unifi:v10.0, louislam/uptime-kuma:2, ghcr.io/tronbyt/server:2); others use :latest.
2. Also track these, which don't run on infra01: Hermes Agent (Nous Research), Podman, Ollama, Home Assistant, Pi-hole, AWTRIX 3 firmware.
3. For each project, use web search and page extraction on its official release source (GitHub releases or the project's own release notes) to find stable releases. Ignore betas, release candidates and nightlies.
4. Use your memory to keep the latest version you've already reported for each project. Only report releases newer than that, then update your memory. On the first run, record current versions and report only what was released in the last 7 days.
5. For pinned images, say whether the new release fits the pinned tag (arrives on the next pull) or needs a tag bump in the compose file. For :latest images, say it arrives on the next recreate.
6. Flag breaking changes, required migrations, security fixes and config changes, one line each, with a link to the release notes. Don't guess at contents you couldn't read; say so instead.

Format:
- If nothing new: one line, "Release watch: nothing new this week."
- Otherwise: a one-line headline with the count, then one bullet per project: name, old -> new, why it matters (breaking / security / notable), link.
- No preamble or sign-off.
```

## State lives in Alfred's memory, not in a file here

Step 4 keeps a *last reported version* per project in Hermes's own memory, which is
in `~hermes/.hermes/state.db`. Like `cron/jobs.json`, that is the gateway's own store
and this playbook neither writes nor reads it, so an `--tags agent` run does not reset
it. Nothing in this repo can seed it either.

The consequence worth knowing: **a rebuilt host re-baselines.** Provisioning a new Mac
mini from this playbook gives you the job (once you paste it back) but not the history
behind it, so the first run after a rebuild takes the first-run branch of step 4 —
record current versions, report only the last 7 days — and anything reported before
the rebuild can be reported again. That is the designed behaviour rather than a fault,
but it means the weekly digest is not a complete changelog across a rebuild.

For the same reason the memory cannot be reviewed or corrected from here. If a version
is recorded wrongly, it is fixed by telling Alfred, not by editing a file.

## Notes on the prompt as written

Two things to be aware of, neither of them changed above, because the prompt is
recorded verbatim:

- **Pi-hole is in the step 2 list of things that "don't run on infra01", but it does.**
  `pihole` is one of the twelve compose projects `image-drift` reports, and it is
  running. Alfred will therefore meet it twice: once from step 1 and once from step 2.
  The likely effect is a duplicate or a confused tag analysis in step 5, not a failure.
  Moving Pi-hole out of the step 2 list would resolve it.
- **Step 1's parenthesis is the same closed-world instruction `morning-digest` uses.**
  That is deliberate and should stay, but it means adding a command to the `hermes-ro`
  allow-list does nothing for this job until the prompt here names it, exactly as
  described in `hermes-host.md`.
