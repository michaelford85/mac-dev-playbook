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

- **Live job:** **not created yet.** This is the proof job: it exists here before it
  exists on the mini. It gets created through Slack once Lucius is deployed and
  answering, and the point of it is to show that a web-only agent with no terminal
  can still run a scheduled job and deliver it. Once it is created, read the stored
  prompt back out of `jobs.json` and compare the whole of it with the block below —
  not a grep for a phrase, which cannot tell you two documents agree — then record
  the job ID, the next run time and the result here.
- **Job ID:** unknown until it is created.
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

Hermes rewrites some of what it stores: it strips a creation wrapper, and it has
rewritten `-` list markers to `•` in Alfred's jobs. Slack also curls quotes, which is
harmless in prose but not where quotes are data — it broke a JSON example in
release-watch. Expect the stored text to differ from what was sent, read it back, and
make this file match what is actually stored rather than what was pasted.
