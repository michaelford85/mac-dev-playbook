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

- **Live job:** **in sync**, compared in full rather than by grep. On 2026-11-28 the
  whole of `cron/jobs.json` was read back from the mini and this job's `prompt`
  field compared character by character against the block below: equal, 1603 bytes.
  The earlier grep check — the step 2 phrase, which returned one line and no Pi-hole
  — was passing while the block below was *wrong*, because it carried a creation
  wrapper that Alfred had stripped and `-` bullets he had rewritten. A grep for a
  phrase that appears in both texts cannot tell you the texts are the same; only
  reading the stored prompt back can. Do that.
- **Job ID:** `73405f89aa44`, confirmed: it appears in the job's own Slack header
  on the first run, `Cronjob Response: release-watch (job_id: 73405f89aa44)`.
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
- **Toolsets:** `enabled_toolsets: null` in the live `jobs.json`, which is
  unrestricted **in practice, not just by inference**: the first run read and linked
  GitHub release pages for Grafana, Hermes, Podman, Ollama and Home Assistant, so web
  search and page extraction both work. The job therefore gets the gateway's default
  set less the two disabled globally in `hermes.config.yml` (`computer_use`,
  `desktop_ui`), which is what steps 3 and 4 need.
  Worth knowing because `morning-digest` is deliberately restricted to
  `["terminal"]`, which is enough for SSH commands and nothing else: if this job is
  ever given that restriction, or starts reporting "nothing new this week" every week
  while releases are obviously shipping, check this field before suspecting the
  release sources. A missing web toolset looks exactly like a quiet week.

## The prompt

This block is the prompt **as stored**, read back from `cron/jobs.json` on
2026-11-28 — not the message that created the job. Those are not the same text, and
the difference is Alfred's: he strips the creation wrapper (`Create a scheduled job
named ...` / `Job instructions:`) and rewrites the Format bullets from `-` to `•`
before storing what is left. Compare against this block, and paste this block when
re-pasting into the existing job. It is stored with no trailing newline.

```text
You are producing the Titan Manor weekly release watch.

1. Find what's running on infra01 with `ssh infra01 image-drift` and `ssh infra01 containers` (the only commands to use; don't try others). Note each image and its tag. Some are pinned (e.g. jellyfin/jellyfin:12.4, jacobalberty/unifi:v10.0, louislam/uptime-kuma:2, ghcr.io/tronbyt/server:2); others use :latest.
2. Also track these, which don't run on infra01: Hermes Agent (Nous Research), Podman, Ollama, Home Assistant, AWTRIX 3 firmware.
3. For each project, use web search and page extraction on its official release source (GitHub releases or the project's own release notes) to find stable releases. Ignore betas, release candidates and nightlies.
4. Use your memory to keep the latest version you've already reported for each project. Only report releases newer than that, then update your memory. On the first run, record current versions and report only what was released in the last 7 days.
5. For pinned images, say whether the new release fits the pinned tag (arrives on the next pull) or needs a tag bump in the compose file. For :latest images, say it arrives on the next recreate.
6. Flag breaking changes, required migrations, security fixes and config changes, one line each, with a link to the release notes. Don't guess at contents you couldn't read; say so instead.
Format:

• If nothing new: one line, "Release watch: nothing new this week."
• Otherwise: a one-line headline with the count, then one bullet per project: name, old -> new, why it matters (breaking / security / notable), link.
• No preamble or sign-off.
```

## State lives in Alfred's memory, not in a file here

Step 4 keeps a *last reported version* per project in Hermes's own memory, which is
in `~hermes/.hermes/state.db`. Like `cron/jobs.json`, that is the gateway's own store
and this playbook neither writes nor reads it, so an `--tags agent` run does not reset
it. Nothing in this repo can seed it either.

**The baselines already exist.** The first run was on 2026-11-28 at 11:41 and recorded
them, so the Monday run takes the incremental branch of step 4 — report only what is
newer than what it already holds — rather than the first-run branch.

The consequence worth knowing: **a rebuilt host re-baselines.** Provisioning a new Mac
mini from this playbook gives you the job (once you paste it back) but not the history
behind it, so the first run after a rebuild takes the first-run branch of step 4 —
record current versions, report only the last 7 days — and anything reported before
the rebuild can be reported again. That is the designed behaviour rather than a fault,
but it means the weekly digest is not a complete changelog across a rebuild.

For the same reason the memory cannot be reviewed or corrected from here. If a version
is recorded wrongly, it is fixed by telling Alfred, not by editing a file.

## Notes on the prompt as written

One thing to be aware of, not changed above:

- **Step 1's parenthesis is the same closed-world instruction `morning-digest` uses.**
  That is deliberate and should stay, but it means adding a command to the `hermes-ro`
  allow-list does nothing for this job until the prompt here names it, exactly as
  described in `hermes-host.md`.
