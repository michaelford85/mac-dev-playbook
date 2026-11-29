# Scheduled job: morning-check (Lucius)

Lucius's jobs live in `~lucius/.hermes/cron/jobs.json` on the Mac mini — a different
file from Alfred's, under a different account, written by a different gateway. As
with Alfred, that file is **not** managed by this playbook: the `hermes_host` role
writes only `config.yaml` and `.env` in each agent's Hermes home, so an
`--tags agent` run does not overwrite, reset or remove a job. To change a job, change
it through Hermes (in Slack, or `hermes cron` as the `lucius` user) and paste the
text below.

Alfred's job files stay at `hermes-jobs/`; Lucius's live in `hermes-jobs/lucius/`.
Two agents, two sets of jobs, one place each.

This file is the tracked source of truth for the prompt, because the live copy is not
under version control. If you change the job, change this file in the same commit.

- **Live job:** **in sync, exactly.** Created 2026-11-29 and the whole of
  `~lucius/.hermes/cron/jobs.json` read back: this job's `prompt` field is
  byte-for-byte the block below, 412 bytes, sha256 `fc89ed2d3f57a6e3…`. Not
  "equivalent once quotes are folded", as Alfred's two are — identical. First run
  Monday 2026-11-30 07:35 America/Chicago (`-06:00`, so the zone took rather than
  being recorded as UTC). `enabled_toolsets` is null, so it inherits his config:
  the 18-toolset deny list applies to the job as much as to a chat turn.
- **Job ID:** `b89c5d6a9f3f`, from the creation output and confirmed in
  `hermes cron list`.
- **Created with the CLI, not through Slack, for two reasons.** Lucius refused to
  create it himself, and he was right to: his SOUL.md block says he takes no action
  on anyone's behalf, and creating a scheduled job is an action. He has
  `cronjob_manage` and could have; the boundary stopped him, not the tooling. That
  conflict between "read-only" and "creates his own proof job" was in the plan from
  the start and nobody noticed until he said so.
  The second reason is why this file now matches to the byte. Pasted into Slack, the
  prompt arrived with the newline between "today's date." and "Keep it under 6
  lines." swallowed by list rendering — Lucius quoted it back and offered to store it
  that way. Through the CLI the prompt went as a file, copied to the mini (checksum
  verified on arrival) and read with `$(cat)`, so it never met Slack's renderer or a
  shell quote. **For a prompt whose exact text matters, the CLI is the better route**,
  and the comparison afterwards is what proves it rather than assumes it.
- **Schedule:** daily `35 7 * * *`, `America/Chicago`. Five minutes after Alfred's
  digest, which is deliberate: the two agents share a Mac and two model-using turns
  at the same minute is the one collision this host can actually feel.
- **Delivery:** Lucius's home channel, `#briefing` — its ID is `lucius_slack_chat_id`,
  a `macmini` group var in the gitignored `inventory`, reached through his `slack`
  entry in `hermes.config.yml`. The ID itself is deliberately not written here: this
  repo is public.
- **Tools used:** web search and web extraction, and nothing else. Lucius has no
  terminal, no file tools, no browser and no SSH — see the Two agents section of
  [`hermes-host.md`](../../hermes-host.md). A failure to reach the web must therefore
  be reported, not worked around: he has no second way to find the weather, and the
  prompt says so.
- **Why it is closed-world about failure:** the last instruction ("If web search
  fails, say so plainly instead of guessing the weather") is the same discipline as
  Alfred's monitor commands failing loudly rather than returning an empty list. A
  cheerful forecast with no source behind it is worse than a line saying the search
  broke.

## Prompt

Paste exactly this, with no wrapper text around it:

```
Each morning, post a short check-in to #briefing for Chicago, IL (America/Chicago).
1. Today's weather: high and low in °F, chance of precipitation, and anything notable (wind chill, snow, storms, air quality alerts). Use web search; name the source you used.
2. One line: 'Lucius is running.' followed by today's date.
Keep it under 6 lines. If web search fails, say so plainly instead of guessing the weather.
```

Hermes rewrites some of what it stores when a job is created through chat: it strips
the creation wrapper, and it rewrote `-` list markers to `•` in Alfred's jobs. Slack
also curls quotes, harmless in prose but not where quotes are data — that broke a JSON
example in release-watch. **None of it happened here**, because none of it is Hermes
being unpredictable: it is what the chat path does. The CLI stored the 412 bytes it
was given. Either way the rule stands: read the stored prompt back and make this file
match what is stored, not what was sent.
