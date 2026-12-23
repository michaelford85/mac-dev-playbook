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
  **Moved to `#morning` on 2026-12-06, and in sync again, exactly.** The stored
  `prompt` is byte-for-byte the block below, **411 bytes, sha256 `b5f7dff6a28bda0f…`**;
  the tracked block with `#morning` put back to `#briefing` hashes to the old 412-byte
  `fc89ed2d3f57a6e3…`, so the one word is the whole change. `enabled_toolsets` is
  `["web", "no_mcp"]`, read back from `jobs.json`. See "Moving to `#morning`" below.
- **NWS alerts read directly, 2026-12-21.** The check-in said "I didn't find any
  active alerts ... I didn't check for them directly": it only ever read the point
  forecast. Step 2 now reads `https://api.weather.gov/alerts/active?zone=ILZ104,ILC031`
  with page extraction. `ILZ104` is the Central Cook forecast zone and `ILC031` is Cook
  County, the zone and county NWS gives for Chicago's own city point. They are city-level
  codes, so no coordinates are written anywhere. The post says "NWS alerts: none active."
  or gives one line per alert with its headline and start and end times. Lucius's own
  `web_extract` was tried on that URL first (through his launcher, no job run): it
  returns the GeoJSON as text, `"features": []` when nothing is active. Only
  `prompt` changed: `enabled_toolsets` is still `["web", "no_mcp"]` and
  `wrap_response` false, and the guard passed for all rows and jobs.
  **Installed 2026-12-21 09:56 with `hermes cron edit --prompt`, in sync, exactly:**
  **888 bytes, sha256 `b42a7cc0e4c8d39d…`**, staged on the mini and checksum-verified,
  read back equal to the block below. The previous version, 411 bytes `b5f7dff6…`,
  matched what was stored before the edit. First check: the 2026-12-22 07:35 run.
  Checked: 12-22 and 12-23 both said "NWS alerts: none active."
- **Fixed layout, NWS only, 2026-12-23.** The layout drifted: bold bullets on 12-22,
  paragraphs on 12-23 with AccuWeather and Weather Underground added, and "I didn't
  check air quality" / "I didn't find an air quality reading" lines. The prompt now
  gives the exact five lines (a `Chicago, <Day Mon DD> (source: NWS)` header, Today,
  Next few days, NWS alerts, Lucius is running) and says nothing else, no bold, no
  other source and no web search. The forecast now comes from the NWS **zone**
  forecast, `https://api.weather.gov/zones/forecast/ILZ104/forecast`, not a point
  forecast: 12-22's source link carried latitude and longitude, and the zone forecast
  and its page (`MapClick.php?zoneid=ILZ104`) carry none. Lucius's own `web_extract`
  was tried on that URL first: all 13 periods, with gusts and chance of
  precipitation. The two zones were confirmed on 12-21 from NWS itself: `ILZ104` is
  "Central Cook", IL, and `ILC031` is "Cook", IL, both office LOT. Air quality appears
  only when the forecast or an alert mentions it.
  **Installed 2026-12-23 11:12 with `hermes cron edit --prompt`, in sync, exactly:**
  **1498 bytes, sha256 `5782e6c27d737b8e…`**, staged and checksum-verified, read back
  equal to the block below. `prompt` is the only field that changed; `enabled_toolsets`
  is still `["web", "no_mcp"]`, `wrap_response` false, and the guard passed for both
  agents. The previous version was 888 bytes `b42a7cc0…`. First check: the 2026-12-24
  07:35 run.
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
- **Delivered raw, `wrap_response: false`**, since 2026-12-06, for the reason
  [`morning-brief.md`](morning-brief.md) gives: the default wrapper's footer tells the
  reader to message Lucius to stop or manage the job, which he has no tool for and is
  not allowed to do. Set with `hermes cron edit --no-wrap-response`; the prompt and
  `enabled_toolsets` read back unchanged.
- **Delivery:** `#morning` since 2026-12-06 — its ID is `lucius_morning_chat_id`, a
  `macmini` group var in the gitignored `inventory`. Until then it was Lucius's home
  channel, `#briefing` (`lucius_slack_chat_id`), where `github-weekly` still posts. The
  IDs themselves are deliberately not written here: this repo is public.

### Moving to `#morning`, applied 2026-12-06

This job moved to the new `#morning` channel to sit beside
[`morning-brief`](morning-brief.md), at 07:35 as before. Three changes, each read back
from `jobs.json`: the `enabled_toolsets` write (2) first, through the gateway API as
`morning-brief.md` describes, then (1) and (3) together in one `hermes cron edit`, which
left the stored toolsets as they were:

1. **`--deliver slack:<lucius_morning_chat_id>`**, through `hermes cron edit`. A job's
   delivery target is a per-job field (`deliver`, `"slack:<id>"` in `jobs.json`), not
   his home channel, so this moves one job and leaves `github-weekly` in `#briefing`.
   `#morning`'s ID goes in the gitignored `inventory` beside `#briefing`'s, but unlike
   that one it is **not** referenced from `hermes.config.yml`: nothing in the role reads
   it, because jobs are not managed by this playbook. The inventory is where the value
   is written down, not where Ansible reads it.
2. **`enabled_toolsets` became `["web", "no_mcp"]`**, resolving to `["web"]`. It was
   null until then, which inherits his `cron` platform row. That inheritance is still safe
   now that a second MCP server exists -- the row names its servers explicitly, and on
   the deployed config it resolves without `google`. What is not safe is setting a
   per-job list without the sentinel: a per-job list naming no MCP server gets **every
   enabled server** unioned in, so `["web"]` alone resolves, on this host today, to
   `['github', 'google', 'web']` -- handing this weather job Gmail and GitHub both.
   Setting `["web"]` would therefore be strictly worse than leaving it null. `no_mcp` is
   the whole control. See
   [`morning-brief.md`](morning-brief.md) for the resolver output that shows it. The CLI
   cannot set this field; the gateway's web API can, and that file says how.
3. **One word in the prompt**, `#briefing` to `#morning`. The plan said this job moves
   "unchanged", and it cannot quite: the prompt names its channel in its first line.
   Delivery is decided by `--deliver` and not by that word, so a stale name would not
   misroute anything, but it would have him announce the wrong channel and would leave
   the tracked prompt disagreeing with where the post lands. One word is the smaller
   lie to remove. Staged on the mini from this file's block, checksum-verified on
   arrival, passed as `--prompt "$(cat …)"`, and read back equal to the byte.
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
Each morning, post a short check-in to #morning for Chicago, IL (America/Chicago). Use only the National Weather Service: read the two pages below with page extraction, and use no web search and no other weather source.
Forecast: https://api.weather.gov/zones/forecast/ILZ104/forecast, the NWS forecast for Central Cook (zone ILZ104), which covers Chicago. Its periods are in order, starting now.
Alerts: https://api.weather.gov/alerts/active?zone=ILZ104,ILC031, the active alerts for that zone and Cook County (ILC031).
Post exactly these lines, in this order, and nothing else: no bold, no headings, no other sources, no notes about what you did not find.
Chicago, <weekday> <month> <day>, such as Wed Dec 23 (source: <https://forecast.weather.gov/MapClick.php?zoneid=ILZ104|NWS>)
- Today: high and low in °F, sky, chance of precipitation and the amount when the forecast gives one, wind and gusts. Add air quality only if the forecast or an alert mentions it; otherwise leave it out without saying so.
- Next few days: one line for the next two or three days.
- NWS alerts: none active. Write that when the alerts page's features list is empty. Otherwise write one line per alert instead, each beginning '- NWS alert:', with its headline and when it starts and ends, in Chicago time.
- Lucius is running. followed by today's date, such as Wednesday, December 23, 2026.
If a page can't be read, say so on its own line, such as '- Today: the NWS forecast could not be read.', instead of guessing.
```

Hermes rewrites some of what it stores when a job is created through chat: it strips
the creation wrapper, and it rewrote `-` list markers to `•` in Alfred's jobs. Slack
also curls quotes, harmless in prose but not where quotes are data — that broke a JSON
example in release-watch. **None of it happened here**, because none of it is Hermes
being unpredictable: it is what the chat path does. The CLI stored the 412 bytes it
was given. Either way the rule stands: read the stored prompt back and make this file
match what is stored, not what was sent.
