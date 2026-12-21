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

- **Live job:** **in sync, exactly.** Updated 2026-12-01 with
  `hermes cron edit 73405f89aa44 --prompt "$(cat ...)"` as the `hermes` user, from a
  file staged on the mini and checksum-verified on arrival, then read back by
  slurping the whole of `cron/jobs.json` and comparing this job's `prompt` field
  against the block below in full: byte-for-byte identical, 2281 bytes, sha256
  `c72b367310ab8f5d…`. Schedule (`45 7 * * 1`), timezone, `enabled: true` and
  `enabled_toolsets: null` all unchanged by the edit; `morning-digest` in the same
  file was untouched (5475 bytes, sha256 `9fa8e8ca676c22d8`). Before this the stored
  prompt was the 1891-byte version pasted on 2026-11-29, sha256 `da155d5484ec…`.
  Alfred normalised what Slack had mangled before storing it, and one of those
  corrections mattered: Slack curled the quotes inside the JSON example, and
  `{“<project>”: …}` is not valid JSON, so the job would have written a file nothing
  could parse. He straightened every quote in the prompt, not only those. He also
  moved the blank line from after `Format:` to before it; the block below is his
  text, not the text that was sent.
  Earlier this file was wrong for eight commits because the check was a grep for a
  phrase present in both the right and the wrong text. A substring cannot tell you
  two documents agree. Read the stored prompt back and compare all of it.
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
- **Toolsets: `["terminal", "web", "no_mcp"]`, as of 2026-12-14.** Until then the
  field was `null`, which resolved to all 16 of the gateway's toolsets, `memory`,
  `cronjob`, `file`, `skills`, `code_execution` and `delegation` among them, for a job
  that reads web pages. On 2026-12-14 the run reached for `execute_code`, the cron
  classifier blocked it (`BLOCKED: execute_code runs arbitrary local Python`), the run
  recovered and posted, and the watchdog then reran it for that line, so `#oracle` got
  the report twice. What the job needs, from the prompt and every run's tool calls
  (11-28 to 12-14): `terminal` for the two `ssh infra01` commands and for `cat` and
  `printf` on the state file, and `web` (`web_search`, `web_extract`) for the release
  sources. The `memory` and `write_file` calls on 11-28 and 11-30 were the one-time
  state-file migration and a workaround for a blocked interpreter; step 4 now names the
  commands to use, and a job that reads the web must not hold a memory write path
  (see the lesson in `hermes-host.md`). Set through the gateway's web API (the CLI has
  no flag; see `hermes-jobs/lucius/morning-brief.md`, "Setting `enabled_toolsets`"),
  read back from `jobs.json`, and resolved before and after: 16 toolsets before,
  `['terminal', 'web']` after (2026-12-14 11:14, HTTP 200). Prompt (2281 bytes,
  `c72b367310ab8f5d…`), schedule, timezone and next run unchanged; `morning-digest`
  unchanged (`["terminal", "no_mcp"]` -> `['terminal']`). A missing `web` toolset
  looks exactly like a quiet week: if the job starts reporting "nothing new this week"
  while releases are obviously shipping, check this field first.
- **The homelab skill, attached to the job.** Every run opened with
  `skill_view(titan-manor-homelab)`, which is in the `skills` toolset, now gone. The
  facts step 1 leans on (compare `image-drift` by IMAGE; `code-server` is not in
  Docker; job state lives in `/state`) come instead from the job's own `skills` field
  (`hermes cron edit 73405f89aa44 --skill titan-manor-homelab`): the scheduler loads
  the skill's text into the run's prompt itself (`cron/scheduler_prompt.py`,
  `_load_cron_skill_parts`), so the job keeps the facts without `skill_manage` or
  any other toolset. Read back: `skills: ["titan-manor-homelab"]`, and the
  scheduler's own loader returns the skill's full 5871 characters.

- **Rules in the skill, 2026-12-21 (v1.5.1).** The prompt is unchanged
  (`c72b367310ab8f5d…`). The 12-21 report's four faults are fixed in the skill the job
  loads: Hermes compared with what is installed (`/state/hermes-installed.json`,
  written by the watchdog) and never `hermes update`; the headline count taken from
  the bullets; a `_noticed` key in `/state/release-watch.json` so an unexplained item
  is not repeated; and a "Known and deferred" line for ddns-route53's pin and Hermes.
  See "v1.5.1" in `hermes-host.md`. First run under it: Mon 12-28 07:45.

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
4. Keep the latest version you've reported for each project in /state/release-watch.json, as {"<project>": {"version": "<version>", "reported": "<YYYY-MM-DD>"}}. Read it before checking releases; only report releases newer than what it records; then write the updated file. If the file doesn't exist, create it from the last-reported versions in your memory, then remove those version entries from your memory. If it doesn't exist and your memory has none, record current versions and report only what was released in the last 7 days. Read the file with `cat /state/release-watch.json` and write it with one redirection, for example `printf '%s' '<the whole JSON>' > /state/release-watch.json`. Do not pass a script to an interpreter (`python3 -c`, `sh -c`, `node -e`, or any other -c/-e flag): this job runs with nobody present to approve a command, and Hermes blocks those, so the state file would silently not be written.
5. For pinned images, say whether the new release fits the pinned tag (arrives on the next pull) or needs a tag bump in the compose file. For :latest images, say it arrives on the next recreate.
6. Flag breaking changes, required migrations, security fixes and config changes, one line each, with a link to the release notes. Don't guess at contents you couldn't read; say so instead.

Format:
• If nothing new: one line, "Release watch: nothing new this week."
• Otherwise: a one-line headline with the count, then one bullet per project: name, old -> new, why it matters (breaking / security / notable), link.
• No preamble or sign-off.
```

## State lives in a file, as of 2026-11-29

Step 4 keeps a *last reported version* per project in `/state/release-watch.json`
inside the sandbox, which is `~hermes/.hermes-state/release-watch.json` on the Mac.
That directory is created by the `hermes_host` role and mounted read-write by
`hermes_container_volumes`; the file itself is the agent's, and this playbook never
writes or reads it.

```json
{"<project>": {"version": "<version>", "reported": "<YYYY-MM-DD>"}}
```

**It used to live in Hermes's memory** (`~hermes/.hermes/state.db`), and the first run
on 2026-11-28 at 11:41 recorded the baselines there. Step 4 therefore carries a
one-time migration: if the file is missing, build it from the versions in memory and
then clear those entries from memory, so the two cannot drift apart and disagree. The
third branch — no file and nothing in memory — is the genuine first run on a new host.

Why move it. Memory is the agent's to rewrite and the agent's to lose: `hermes memory
reset` takes the baselines with it, nothing outside Alfred can read them, and a wrong
version can only be fixed by asking him. A file can be read with `cat`, corrected with
an editor, and is covered by a backup of `~hermes`. The capped built-in `MEMORY.md`
was *not* the reason — it is 547 characters against a 2,200 limit.

**A rebuilt host still re-baselines**, unless the state directory is restored with it.
`~hermes/.hermes-state` is outside `~hermes/.hermes`, so a backup scoped to the Hermes
home will miss it; that is a thing to get right when the backup playbook is written.
Without it the first run after a rebuild takes the third branch — record current
versions, report only the last 7 days — and anything reported before the rebuild can
be reported again.

## Notes on the prompt as written

Two things to be aware of:

- **Step 4 names how to read and write the file, as of 2026-12-01.** The
  2026-11-30 run tried to write the state file by passing a script to an
  interpreter and was refused: `BLOCKED: Command flagged as dangerous (script
  execution via -e/-c flag) but cron jobs run without a user present to approve
  it`, logged at 07:46:07 in `~hermes/Library/Logs/hermes-gateway.log`. **No state
  was lost:** `~hermes/.hermes-state/release-watch.json` is 1337 bytes with an mtime
  of 2026-11-30 07:46, so he found another way to write it inside the same minute,
  and every entry still reads `"reported": "2026-11-28"` — the 22 baselines are
  intact. What the block cost was a turn, not the file. It is still worth fixing,
  because nothing outside the log says it happened: the run reported `ok`, and
  `hermes cron incidents` says "No cron failure incidents recorded." The guard is
  right — an unattended agent should not be running arbitrary scripts — so the
  prompt now names two commands that do the job without one. `cat` and a
  redirection are both in reach of the terminal tool inside the sandbox.

- **Step 1's parenthesis is the same closed-world instruction `morning-digest` uses.**
  That is deliberate and should stay, but it means adding a command to the `hermes-ro`
  allow-list does nothing for this job until the prompt here names it, exactly as
  described in `hermes-host.md`.
