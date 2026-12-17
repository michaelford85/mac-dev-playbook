# Hermes upgrade to v1.0.3: research and plan

Phase 1, research only, 2026-12-14. Nothing was changed on the Mini and nothing
was updated. The only things read there were `git describe`, file listings and
sizes, copies of each agent's `config.yaml` and `cron/jobs.json`, and today's
toolset resolver, fed in over stdin so no file was written. Every v1.0.3 claim
below was checked against the v1.0.3 source (tag `v1.0.3`, commit `0d1146454c`),
not only the release notes. File:line references are into that tree unless a
version is named.

## Where we are

| | Alfred (`hermes`) | Lucius (`lucius`) |
| --- | --- | --- |
| Installed | v0.23.4 (`8fc0374447`), detached checkout; **v1.0.3 since 2026-12-16 (D1)** | v0.23.5 (`a428f5344f`), detached checkout; **v1.0.3 since 2026-12-17 (D2)** |
| Install | git in `~/.hermes/hermes-agent` (blob:none clone), vendored toolchain in `~/.hermes/tools` | same |
| Target | v1.0.3, pinned | v1.0.3, pinned |

Releases in the window: 0.23.5 (11-27), 0.23.6 (12-01), 1.0.0 (12-08), 1.0.1 and 1.0.2
(12-10), 1.0.3 (12-12). **v1.0.4 came out today (12-14).** It matters in two ways:

- `hermes update` (and Slack `/update`) can no longer land on v1.0.3. Stable means
  "latest published release" (`hermes_cli/source_releases.py:204-215`), so the pin
  has to go through `install.sh --commit` or a manual checkout.
- v1.0.4 turns plugin auto-apply on by default (`config_defaults.py:1666` at v1.0.4,
  `"auto_apply": True`; v1.0.3 has `False` at `:1671`). We set it explicitly, so a
  later step to v1.0.4 doesn't depend on that default.

The patch notes (0.23.5, 0.23.6, 1.0.1 to 1.0.3) are roll-ups. They say that most
of each window is "undocumented here on purpose" until v1.1.0. The 1.0.0 notes are
the only curated ones. That is why everything below comes from the source.

## Verdict

**No blocker in the safety model.** On v1.0.3, against copies of both agents'
files, every platform row and every job resolves exactly as it does today. The cron
classifier, the prompt scans, the memory gates and the watchdog's log lines are
all unchanged.

**Five things must be in place before either agent moves.** None of them is a
v1.0.3 safety regression; they are new defaults that 1.x brings with it:

1. **Default plugins.** On every gateway start and every update, 1.x fetches the
   *live* online catalog and installs the plugins marked default
   (`hermes_cli/default_plugins.py:1-23`, `:103-107`). Pinning Hermes does not pin
   these. Today that means four plugins: Hermes Mobile, Google Gemini, Weixin and
   QQ Bot. They get enabled, and Hermes writes `_default_plugins_installed` and
   `plugins.enabled` into our Ansible-owned `config.yaml`. Hermes Mobile registers
   a `mobile_device` toolset with no `default_platforms`. Plugin toolsets are on by
   default on every platform, Lucius's explicit allow-lists included
   (`tools/toolsets.py:941-952`, unchanged from 0.23.5). Its tools hide until a
   phone is paired (`check_fn=has_paired_device`). It still adds hooks on every
   API call, dashboard routes and two background threads. Fix:
   `security.allow_lazy_installs: false`. Second layers: the four in
   `plugins.disabled`, and `mobile_device` in both deny lists.
2. **Gateway restart on update.** Our LaunchDaemon runs plain `hermes gateway`.
   Without `--external-supervisor` in the argv, an update arms a detached watcher
   that relaunches the gateway from the update's own shell
   (`hermes_cli/gateway.py:984-995`, same in v0.23.4 at `:979`). That races
   launchd's KeepAlive, and the relaunched gateway lacks our plist's environment
   (`DOCKER_HOST`). Fix: `hermes gateway run --external-supervisor`. The flag
   exists in v0.23.4 (`hermes_cli/subcommands/gateway.py:110`), so this can ship
   first.
3. **The pin.** The role installs once (`creates:` the binary) and never upgrades.
   It needs a pinned version per agent and an explicit, opt-in upgrade task.
4. **Rollback depends on our backup.** v1.0.3 migrates `config.yaml` (version 54 to
   58) and `state.db` (schema 33 to 35). Nothing reverses either, and a downgrade
   is unsupported but not refused. Restoring means our own copy of the home taken
   while the gateway is stopped.
5. **Self-update paths.** `updates.check`, `plugins.auto_update_check_hours`,
   `plugins.auto_apply` and Slack `/update` (allowed on Slack,
   `gateway/run.py:3674-3679`) all go to the latest release, not our pin.
   Turn the checks off and never use `/update`.

## A) Safety model

### A1. Toolset resolution: UNCHANGED

**Evidence.**
- `_resolve_cron_enabled_toolsets` (`cron/scheduler.py:468`) and
  `_merge_mcp_into_per_job_toolsets` (`:440`) differ from v0.23.5 only in two import
  lines. `_get_platform_tools` moved from `hermes_cli/tools_config.py` to
  `tools/toolsets.py:985`, and `hermes_cli.tools_config` re-imports it.
- The precedence is the same:
  - **Per-job `enabled_toolsets` replaces the cron row.** A non-empty list goes
    through the MCP merge, and an explicit empty list is zero tools
    (`scheduler.py:487-492`).
  - **A job with no list uses `platform_toolsets.cron`.** Resolution fails closed
    with a `RuntimeError` (`:493-500`).
  - **`no_mcp` is stripped and adds no server** (`:444-446`).
  - **Naming any configured server, enabled or not, adds nothing else**
    (`:455-458`). Otherwise every enabled server is unioned in.
  - **`agent.disabled_toolsets` is applied last** (`tools/toolsets.py:1050-1054`).
- One behavioural change, and it doesn't affect us. The context-engine toolset is
  now added *after* the deny list (`toolsets.py:1056-1060`), so
  `agent.disabled_toolsets` can no longer remove it. It only appears when a
  non-default context engine is configured (`:955-960`). Neither agent has one,
  so Lucius's `context_engine` deny entry still matches nothing, as it does today.
- Plugin toolsets now also honour a plugin's `default_platforms`
  (`toolsets.py:941-952`). A plugin with no `default_platforms` behaves as before:
  on everywhere.

**Rerun.** Hermes's own functions, on the installed versions (live, on the Mini, script
over stdin) and on v1.0.3 (locally, against copies, in a scratch `HERMES_HOME`, no
gateway). The output is identical. Copies, config and jobs were byte-identical after
the v1.0.3 run.

| Agent | Row / job | Configured | Today (0.23.4 / 0.23.5) | v1.0.3 |
| --- | --- | --- | --- | --- |
| Alfred | `slack` row | none (deny list only) | 16: browser, clarify, code_execution, connections, cronjob, delegation, file, image_gen, memory, session_search, skills, terminal, todo, tts, vision, web | same 16 |
| Alfred | `cron` row | none | same 16 | same 16 |
| Alfred | morning-digest `c9f482d726cc` | `["terminal","no_mcp"]` | `terminal` | `terminal` |
| Alfred | release-watch `73405f89aa44` | `["terminal","web","no_mcp"]` | `terminal, web` | `terminal, web` |
| Lucius | `slack` row | web, memory, skills, session_search, todo, clarify, mcp-github | clarify, github, memory, session_search, skills, todo, web | same |
| Lucius | `cron` row | same list | same | same |
| Lucius | morning-check `b89c5d6a9f3f` | `["web","no_mcp"]` | `web` | `web` |
| Lucius | github-weekly `0773152019d2` | `["mcp-github","web","no_mcp"]` | `mcp-github, web` | `mcp-github, web` |
| Lucius | morning-brief `a115a4a45507` | `["mcp-google","no_mcp"]` | `mcp-google` | `mcp-google` |

Deny lists: Alfred `computer_use, desktop_ui`; Lucius 18 entries (unchanged). Plugin
toolset keys seen: `a2a` only. It is default-off and resolves into no row, in both versions.

**What this rerun does not cover.** It ran without the plugins a v1.0.3 update would
add. Running the Hermes Mobile plugin locally was not done. From its source
(`device/__init__.py:279`, `ctx.register_tool(..., toolset="mobile_device", ...)`,
no `default_platforms`), it would add `mobile_device` to every row above except
the five per-job lists. The rehearsal (C2) proves that `allow_lazy_installs:
false` keeps it out, and that `mobile_device` in the deny lists strips it if it
gets in anyway.

### A2. Toolset names: none new, eight removed, none renamed

The registry was dumped from both trees (`toolsets.TOOLSETS` plus `resolve_toolset`)
and compared:

- **New core toolsets: none.**
- **Removed: 8.** `feishu_doc`, `feishu_drive`, `hermes-dingtalk`, `hermes-feishu`,
  `hermes-qqbot`, `hermes-wecom`, `hermes-wecom-callback` and `hermes-weixin` moved
  to plugins.
- **Changed contents:** only `hermes-gateway`, which lost the five Feishu tools.
- **Unchanged:** the configurable set (25 names) and `_DEFAULT_OFF_TOOLSETS`
  (`a2a, discord, discord_admin, kanban, spotify, video, video_gen, x_search`).
  That is why Alfred's open default resolves to the same 16.

**New toolsets come only from plugins**, and that is the exposure for a
deny-list-only agent. In v1.0.3's catalog, the defaults that would arrive are:
- `hermes-mobile-app-connector` (`plugin-catalog/hermes-mobile-app-connector.yaml:9`,
  `default: true`, toolset `mobile_device`)
- `google` (`plugin-catalog/google.yaml:9`, `default: ">=1.0.0"`, a model provider
  with no tools)
- `weixin` and `qqbot` (`default: ">=0.24.0"`, messaging platforms that left core)

None of them is a default in the v0.23.4 or v0.23.5 catalogs. The live catalog
can add more at any time, which is why the main fix is to stop the default-plugin
pass, not to list names.

The tool-search bridge (`tool_search` / `tool_call`, already in 0.23.5) reaches
only tools in the session's own resolved set (`tools/deferral.py:866-873`
`scope_block_reason`, `tools/calls.py:336-346`).

### A3. Cron classifier and memory writes: UNCHANGED, one guard stricter

- **Interpreter and `execute_code` blocks.** The code moved from `tools/approval.py`
  to `approval/gate.py`, with the same text:
  - The cron context is `approval/gate.py:781-783` (old `tools/approval.py:761-763`),
    read from `HERMES_CRON_SESSION` (`approval/context.py:220-222`).
  - `cron_mode` defaults to deny (`context.py:482`).
  - The interpreter pattern is `approval/detection/patterns.py:928`, and the
    message is `gate.py:890` `"Command flagged as dangerous (...)"`.
  - The `execute_code` block is `gate.py:1593`.
  - The change: any active deny context now blocks (`gate.py:1591`). Before,
    the first active one decided. Cron has only one context.
- **Assembled-prompt scans.** These are unchanged:
  - `_scan_assembled_cron_prompt` is at `cron/scheduler_prompt.py:406`.
  - `_scan_cron_skill_assembled` is at `cron/prompt_scan.py:134`.
  - `_block_and_pause_job` is at `scheduler_prompt.py:462`.
- **Built-in `memory` tool.** It still has no cron check. The v0.23.4 to v1.0.3 diff
  of `tools/memory_tool.py` is an import and type hints only, so the toolset is
  still the only gate. Lucius's cron row includes `memory`, so morning-brief's own
  list is still what keeps memory out of the job that reads mail.
- **Holographic.** Its `cron_writes` gate reads `agent_context`, which v1.0.3 still
  sets to `"cron"` for cron runs (`agent/agent_init_memory_provider.py:126-127`).
  New and stricter: a cron run's turns reach providers only if the run delivered
  (`agent/memory_cron_retention.py`).
- **New in 1.0: "unattended turns cannot ship code".** It matches shell commands
  only (`approval/detection/remote_vcs.py:83-104`: `gh pr merge`, `gh release`,
  `gh api` writes, `git push` to main/master). It never sees MCP calls. None of our
  jobs runs `gh` or `git push`. If it ever fires, its BLOCKED line falls into the
  watchdog's warn class.

## B) What our setup depends on

### B4. config.yaml keys: all UNCHANGED, version 54 to 58

**Every key we write is still read, under the same name.**
- `terminal` with `backend`, `docker_image`, `container_*` and `docker_volumes`
  (`hermes_cli/config_defaults.py:285`, `:338-356`)
- `agent.disabled_toolsets` (`:267`) and `platform_toolsets`
- `memory.provider` (`:1259`) and `plugins.hermes-memory-store`, still where
  Holographic reads its settings
- `mcp_servers` (B10) and `gateway.message_timestamps` (`:2152`)
- `platforms.slack.home_channel` (`gateway/config.py:434`)
- `onboarding.seen.profile_build_offered` (`agent/onboarding.py:27`)

The deprecated-key list (`hermes_cli/doctor_config.py:16`) names none of ours, and
v1.0.3 knows every toolset name in both copies. `hermes doctor` on the copies:
"Config version up to date (v58)", "No deprecated config keys or env vars", "No
suspicious MCP stdio commands". The only failures were the scratch home's missing
`.env` and plugin.

**`_config_version` goes from 54 to 58** (`config_defaults.py:2660`, steps at
`hermes_cli/config_migrations.py:1094-1107`). `hermes config check` on the copies,
offline in a scratch home, rewrote each file in place (mode 0600 and comments
kept), with exactly this diff:

```
-_config_version: 54
+_config_version: 58
+voice:
+  voice_chat_mode: chained
```

Step 58 pins the old voice default, because the new default is `auto`. Steps 55
to 57 find nothing to change for us. Hermes also leaves `config.yaml.bak-<ts>`
and `backups/config/config.yaml.good.*` files.

**The migration runs** in the boot step, once per install revision
(`hermes_cli/post_update.py:338-346`, from `gateway/run.py:4830`), on `hermes
update`, and on `doctor --fix`. A config templated back to 54 is not re-migrated
on the next start, but `doctor` then warns "outdated (v54 → v58)". So the
template moves to 58, with the `voice` block, in the same deploy as the upgrade
(C0.4). Before that, v0.23.x would read a v58 file as "written by a newer
Hermes".

**Keys Hermes may add itself** (each one would flip-flop with Ansible):
- `_config_version` and `voice.voice_chat_mode`
- `_default_plugins_installed`, `plugins.enabled`, `plugins.disabled` and
  `plugins.disabled_by_update`, from the default-plugin pass
- `known_plugin_toolsets` and `known_builtin_toolsets`, only on a `hermes tools`
  or Desktop toolset save
- `mcp_servers.<n>.enabled: false`, only for a server it judges suspicious (ours
  pass)

With `allow_lazy_installs: false`, the offline test left `config.yaml` entirely
unchanged apart from the migration.

### B5. Cron: schema, flags, gateway API: UNCHANGED

- **`jobs.json`.** It has no schema version and no migration. `load_jobs`
  (`cron/jobs.py:1386`) rewrites only for repairs. All 5 jobs loaded and saved on
  v1.0.3, and only `updated_at` changed. `enabled_toolsets`, `skills` and
  `wrap_response` came through as stored.
- **`hermes cron` flags.** `hermes_cli/subcommands/cron.py` is byte-identical in
  v0.23.4, v0.23.5 and v1.0.3:
  - `edit` (`:135`), `--skill` (`:147`), `--no-wrap-response` (`:35`) and `run`
    (`:212`) are where they were.
  - There is still no toolsets flag.
  - Tested on a copy: `cron edit --prompt ... --skill ... --no-wrap-response`
    kept `enabled_toolsets`.
- **`wrap_response`.** The default `cron.wrap_response: True`
  (`config_defaults.py:1782`) is overridden per job (`cron/scheduler_delivery.py:1806-1814`).
- **Gateway HTTP API.**
  - `PUT /api/cron/jobs/{job_id}` (`hermes_cli/web_routers/cron.py:844`) takes the
    body `{"updates": {...}}`. The updatable fields, `enabled_toolsets` included,
    are identical (`:58-63`), and an empty list is still a zero-tool list
    (`:113-116`).
  - The `x-hermes-gateway-ticket` header is unchanged
    (`hermes_cli/dashboard_auth/native_http.py:15`).
  - A request with an Origin header is still refused (`native_http.py:201`).
  - `?profile=` must still match the ticket's home.
  - `gateway tickets --serve` is unchanged (`hermes_cli/subcommands/gateway.py:178-197`).
- **Delivery.**
  - All 5 jobs resolve to `('slack', <chat>, no thread, explicit)` on v1.0.3.
  - The Inbox is used only when `deliver` is `inbox`. That is the default only for
    jobs created from Desktop or Web (`cron/inbox.py:10-13`).
  - `cron_fresh_thread_per_run` is still off.
  - `cron.allow_agent_scheduling: False` (`config_defaults.py:1748`) is unchanged.
    So is `prompt_caching.cache_ttl: auto` (`:689`), which is already in v0.23.5.

### B6. The watchdog's inputs: UNCHANGED, no watchdog change needed

Every line the watchdog parses has the same format string and logger in v1.0.3.
This was proved by rendering each line through both versions' real
`setup_logging` and loggers, then parsing them with the watchdog's own
`read_lines` / `build_runs` / `classify`. The results were identical.

| Line | v1.0.3 | Format |
| --- | --- | --- |
| start | `cron/scheduler.py:2454` | `Running job '%s' (ID: %s)` |
| completed | `cron/scheduler.py:2496` | `Job '%s' completed successfully` |
| failed | `cron/scheduler.py:2507` | `Job '%s' failed: %s` (logger.exception) |
| delivered | `cron/scheduler_delivery.py:1596`, `:1660` | `Job '%s': delivered to %s:%s` (logger `cron.scheduler`) |
| delivery error | `cron/scheduler_delivery.py:1626`, `:1657` | `Job '%s': delivery error: ...` |
| turn start | `agent/turn_context.py:1334` | `conversation turn: session=... platform=%s ...` (cron still `platform="cron"`, `scheduler.py:2379`) |
| turn end | `agent/turn_finalizer.py:384` | `Turn ended: reason=%s ...` (`guardrail_halt` still set, `turn_tool_round.py:195`) |
| terminal ok | `agent/tool_executor.py:1127`, `:1415` | `tool %s completed (%.2fs, %d chars)` |
| terminal check | `tools/terminal_tool.py:1815` | `Terminal requirements check failed: %s` (untagged, logger `tools.terminal_tool`) |
| check_fn | `tools/registry.py:393`, `:480`, `:487` | `check_fn %s %s; ...` |
| circuit breaker | `tools/mcp/policy.py:275` (moved) | `MCP server '...' rejected the last %d calls` |
| BLOCKED | `approval/gate.py:890` (moved) | `BLOCKED: Command flagged as dangerous (...)` in the tool-error line |

Logging (`hermes_logging.py`):
- The format is `"%(asctime)s %(levelname)s%(session_tag)s %(name)s: %(message)s"`
  (`:107`), with a session tag of `" [<sid>]"`.
- Files and rotation are unchanged: `agent.log` 5 MB × 3, `errors.log` (WARNING and
  up) 2 MB × 2, `gateway.log` 5 MB × 3 (`:427-430`).
- The only diff in the file adds component prefixes for `hermes logs --component`.
- There is no JSON mode and no new file. The rerun path (`hermes cron run <id>`,
  synchronous) is unchanged.

One gap exists in both versions and is not caused by the upgrade.
`turn_finalizer.py:397` can write `Turn ended with pending tool result ... Turn
ended: reason=...`, which the anchored `^Turn ended: reason=` does not match.
That can be a later tidy-up.

### B7. Terminal check: UNCHANGED, the Podman warm-up still matters

- The requirements probe moved to the top-level `terminal_backends/backends.py:437`.
  It is still `subprocess.run([executable, "version"], ..., timeout=5)`, and there
  is no setting for it.
- The container-start probe is `terminal_backends/docker.py:536` (`timeout=5`).
- The cache stayed in `tools/registry.py:208` (`_CHECK_FN_TTL_SECONDS = 30.0`).
  Grace, probe timeout and cache code are identical.
- A failed check still drops `terminal` and the file tools for 30 s, with the same
  log line. So the `--time=0` warm-up drop-in is still what stops the 07:30
  timeout.

### B8. Slack adapter: UNCHANGED for us

- `format_message` is byte-identical (`plugins/platforms/slack/adapter.py:3087`). A
  sample ran through both versions with identical output:
  - `<url|label>`, `<@...>` and `<#...>` are protected.
  - Code spans and code blocks are protected.
  - `[t](u)` becomes `<u|t>`.
  - `_standalone_format_mrkdwn` (the cron delivery path) gives the same result.
- Long replies still split at 39000 characters. The "long reply as a `.md` file"
  change is Telegram and Discord only.
- Socket Mode is unchanged, and so are the bot scopes (`hermes_cli/slack_cli.py` is
  byte-identical).
- The manifest's slash-command list changed. That matters only if we ever
  regenerate the app manifest, which we don't (see `hermes-host.md`).
- `gateway.message_timestamps.enabled` is the same key with the same default off
  (`config_defaults.py:2152`). The home-channel fields are identical
  (`gateway/config.py:437`).
- New by default, and harmless:
  - Replies to slash commands typed in a channel are now ephemeral.
  - A file shared or forwarded by another member reaches the agent as a path, not
    inlined text.
  - `rich_blocks` is still off.

### B9. Skills, curator, SOUL.md: UNCHANGED

- **Layout.** `skills/<category>/<name>/SKILL.md` is unchanged.
- **Curator lock and `.usage.json`.** `hermes curator lock` (`hermes_cli/curator.py:244`,
  `:685`) and `.usage.json` (`tools/skill_usage.py:52`, `:593`, `:601`) are unchanged,
  and the lock key is still the directory name.
- **Cron skill loading.** It is unchanged: `cron/scheduler_prompt.py:207`, `:238`
  `skill_view`, `:252` `bump_use`.
- **SOUL.md.** It is written only when missing or exactly a known stock template
  (`hermes_cli/config.py:511`, `default_soul.py:63`). Our managed block means it
  never matches, so it is left alone. No config migration from 54 to 58 touches it.
- **`skills.index_desc_limit`.** Not new: it is already in v0.23.4, default 60.

### B10. Plugins and MCP: compatible

**Holographic.**
- Both agents are pinned to `715cee5b` (`plugins/.install-metadata.json`).
- v1.0.3's own private-import validator (`hermes_cli/plugin_validate_private_imports.py`)
  gives warnings only, for 11 private imports. All of them import in v1.0.3.
- `hermes_state_wal` is gone, but the plugin tries the public `sqlite_support` first.
- The plugin has no `SessionDB` or `hermes_state` import.
- Its numpy and snowballstemmer ranges fit v1.0.3's pins.

**Holographic catalog pin.**
- v1.0.3's catalog pins holographic at `8e91e977` (0.41.0).
- An update only *reports* that it is behind. Applying needs `plugins.auto_apply`
  (default false in v1.0.3, `hermes_cli/plugins_cadence.py:117-123`).
- Caveat for a rebuild: our `knowledge.yml` install task uses the live catalog, so a
  fresh install gets 0.41.0 or later, not `715cee5b`.

**MCP.**
- The code moved from `tools/mcp_tool_*.py` to `tools/mcp/`, with the same behaviour.
- The SDK is `mcp==2.3.0` in both versions.
- `ServerSpec.from_config` (`tools/mcp/models.py:496`) reads `url`, `headers`,
  `command`, `args`, `env`, `tools` and `trust`.
- `tools.include` is unchanged.
- `${VAR}` expansion (`tools/mcp/transport.py:1299`) is identical, and an unresolved
  header still fails closed (`:1336`).
- `_build_safe_env` (`transport.py:945`) has the same logic. The new
  "secret-source" withholding applies only to variables forwarded automatically,
  never to an explicit `env:` entry, so morning-brief's Google path is unaffected.
- `trust` defaults to full, so there is no new approval prompt.
- Parallel calls stay off.
- workspace-mcp 2.8.0 is installed apart from Hermes, with `uv tool install` into
  `~/.local/bin`. The upgrade doesn't touch it, and the vendored uv stays 0.13.5.

**Stale comments in our files.** The template comment names
`tools/mcp_tool_config.py`, and comments elsewhere name
`hermes_cli/tools_config.py` for `_get_platform_tools`. Fix them with the role change.

### B11. New listeners, daemons, auto-update, telemetry

- **TCP listener: UNCHANGED.** Every gateway already binds one ephemeral loopback port
  (`gateway/run_runtime_listener.py:73-76`, `gateway/run_api.py:293`
  `host="127.0.0.1", port=0`, the same signature as v0.23.5 `:252`).
  `hermes gateway tickets --serve` uses it, and it can't be turned off. New in
  1.0.1, `gateway.api_port` can pin it (default 0). Leave it unset.
- **Webapp: off by default** (`config_defaults.py:981`, `enabled: False`, loopback,
  port 9120; `gateway/webapp_listener.py:116-117`). Only `hermes webapp` or
  `gateway run --listen` turns it on. We set `webapp.enabled: false` explicitly
  anyway.
- **Hermes Mobile** opens no port. It adds routes under the dashboard path and
  two threads, and POSTs to a relay only once paired. It stays out with the
  default-plugin pass off.
- **Starting at login.** A non-interactive install skips the gateway service
  unless asked (`scripts/install.sh:1303`). Plist rewrites only touch an existing
  `~/Library/LaunchAgents/<label>.plist` (`hermes_cli/gateway_launchd.py:617`); we
  have none, because ours are LaunchDaemons. Nothing registers login items.
- **Self-update.** Source checkouts get no background pre-staging. Passive update
  checks run on CLI starts (`hermes_cli/source_check.py:658`) unless
  `updates.check: false`, a key that exists in both versions.
- **Plugin updates.**
  - The gateway checks every 24 h (`config_defaults.py:1668`,
    `auto_update_check_hours`; `0` turns it off).
  - Applying is off in v1.0.3 and on in v1.0.4.
- **Default-plugin pass.**
  - It runs on every gateway boot (`gateway/run.py:4827-4830`, boot steps
    `hermes_cli/post_update.py:338-352`), every update and every install.
  - It fetches `https://hermes-agent.nousresearch.com/docs/api/plugin-catalog.json`
    (`hermes_cli/plugin_catalog.py:45`).
  - Off switches: `security.allow_lazy_installs: false` or
    `HERMES_DISABLE_LAZY_INSTALLS=1` (`default_plugins.py:299-308`). Use the config
    key. The env var also skips the dependency sync after a checkout
    (`hermes_cli/venv_sync.py:559`), which would boot the gateway on a stale venv.
- **Telemetry: UNCHANGED, off.** `telemetry.shared_metrics.enabled: False` and
  `send: False` (`config_defaults.py:2274-2283`), identical to v0.23.4. The
  `telemetry/shared_metrics` directory in each home is install.sh's local receipt,
  never sent while collection is off.
- **Outbound fetches it makes on its own:** the live plugin catalog, plugin update
  checks, the passive Hermes update check (GitHub API and `git ls-remote`),
  models.dev, and the mobile relay once paired.

### B12. Install and update mechanics

- **`hermes update`.**
  - Flags: `--branch`, `--channel stable|canary|main`, `--set-channel`, `--force` and
    `--no-gateway-restart`. There is no tag or ref option.
  - Stable resolves to the latest release, which is v1.0.4 as of today.
  - Its protections: a pre-update snapshot, a rollback to the old SHA if the new
    tree doesn't compile (`hermes_cli/update_cmd.py:890-935`), and a dependency
    sync before the commit point that leaves the old generation selected if it
    fails (`update_completion.py:367-376`).
- **The pin.** `install.sh --commit <sha>` over the existing checkout runs
  `git checkout <sha>` after checking it is on `origin/main` (`install.sh:1033-1041`).
  v1.0.3, v0.23.5 and v0.23.4 all are.
  The alternative is a manual `git checkout --detach v1.0.3`. On the next launch,
  `prepare_launch` (`hermes_cli/venv_sync.py:529`) sees the venv is stale and runs
  the dependency sync and source-completion tail. A manual checkout gets no
  snapshot.
- **Migrations.**
  - config 54 to 58 (`hermes_cli/config_migrations.py:1093-1107`): left-core record,
    MoA advisor model, `delegation.max_iterations` unset, voice mode.
  - state.db schema 33 to 35.
  - skills sync, the default-plugin pass, and the left-core and memory migrations.
    Holographic was already left-core in v0.23.4.
- **Toolchain.** `pm/lock.json` keeps python 3.14.9, node 26.12.1, npm 12.2.2,
  pnpm 12.15.0, uv 0.13.5, ripgrep 15.2.0 and ffmpeg 9.0.1. Only chromium moves,
  from 1248 to 1254, and it is downloaded on first browser use.
- **Downgrade.** Nothing refuses it. `update_downgrade_guard.py` doesn't fire for
  v0.23.4/5, and v0.23.5 opens a v35 `state.db` and a v58 config without
  migrating. But it is unsupported, and anything written after the upgrade is
  lost on restore (`apps/docs/.../updating.md:239-265`). Restore from our own
  backup, not by trusting the old code with new state.

## C) Plan (proposed, not executed)

### C0. Role changes, shipped before any upgrade

All in `roles/hermes_host` and `hermes.config.yml`, deployed with `--tags agent`
per agent. They ship in two parts:

- **C0a, now, on v0.23.4/5:** items 1-3, the version *check* half of 4, then 5
  and 6. Every new key and flag exists in v0.23.4. The rendered configs resolve
  identically on v0.23.5 and v1.0.3, and `hermes doctor` is clean on both.
- **C0b, after the rehearsal:** the upgrade half of 4.

The upgrade then changes only the code.

1. **Plist.** `ProgramArguments` becomes `hermes gateway run --external-supervisor`.
2. **config.yaml template.** New keys (merged into the existing `plugins:` and
   `gateway:` blocks, which today are rendered only for the memory provider and the
   timestamps):
   ```yaml
   security:
     allow_lazy_installs: false   # no default-plugin pass, no live-catalog installs
   updates:
     check: false                 # no passive update checks
   plugins:
     auto_apply: false            # v1.0.4 flips the default to true
     auto_update_check_hours: 0   # no plugin update polling
     disabled: [google, hermes-mobile-app-connector, qqbot, weixin]   # second layer
   webapp:
     enabled: false
   telemetry:
     shared_metrics: {enabled: false, send: false}
   ```
   **What `allow_lazy_installs: false` costs.** It is broader than plugins. It also
   stops Hermes from fetching things on its own:
   - repairing toolchain drift after an update (`hermes_cli/post_update.py:314`)
   - default packages (`hermes_cli/update_cmd_maint.py:1145`)
   - lazy extras such as local speech-to-text
   - the memory-provider migration, which we are already past

   It doesn't gate the dependency sync after a checkout. That is gated only by the
   env var (`hermes_cli/venv_sync.py:560`), so leave the env var unset.

   In 1.x the toolchain is unchanged except Chromium (1248 to 1254). So the upgrade
   task installs Chromium explicitly (`hermes pm install`), or Alfred's browser
   tool fails until it does. The rehearsal proves:
   - the Anthropic provider and Holographic still load
   - v0.23.x ignores the new keys

   If it fails, the fallback is `plugins.disabled` plus a templated
   `_default_plugins_installed` listing the same four. Hermes would then record
   them once and stay stable. But any new default the live catalog adds later
   would still install on the next start, so it is the weaker option.
3. **Deny lists.** Add `mobile_device` to both agents' `disabled_toolsets`. It is
   inert today, and the rehearsal checks that an unknown name doesn't warn or fail.
4. **Pin.**
   - **C0a.** `hermes_version` per agent, at what each runs today (v0.23.4,
     v0.23.5). Every run asserts `git describe --tags --exact-match` against it
     and stops on a mismatch, so a stray `hermes update` is caught at the next
     deploy instead of being configured around.
   - **C0b.** The upgrade sets `hermes_version: v1.0.3` and `hermes_commit:
     0d1146454c1f98757ec420f14ab480c29dc8367e`. On a mismatch, the upgrade task
     runs only with
   `-e hermes_allow_upgrade=true`, so an ordinary `--tags agent` run never moves
   code. The upgrade steps, as the agent user:
   - boot the gateway out
   - run `install.sh --non-interactive --skip-computer-use --commit <sha>` (it
     needs `fetch` of the tag in the blob:none clone)
   - run one foreground `hermes config check` so the dependency sync and
     migrations run where their output can be read
   - install Chromium explicitly
   - read `git describe` back
   - bootstrap the gateway

   The same deploy moves the agent's `config_version` to 58 and adds
   `voice: {voice_chat_mode: chained}` to the template, matching what the
   migration writes (B4).

   Keep the existing `creates:` install for a fresh machine.
5. **Holographic pin.** `plugins install ... --ref 715cee5b...`. The flag exists
   in v0.23.4, v0.23.5 and v1.0.3 (`hermes_cli/subcommands/plugins.py:28`).
6. Fix the stale code references in comments.

**C0a deployed 2026-12-14, 16:42 (Alfred) and 16:43 (Lucius)**, with `--tags agent`, one
agent at a time (commits `26847e0`, `4ec3201`).
- **Version check.** It passed: `v0.23.4` and `v0.23.5`.
- **config.yaml.** Each matches its local render byte for byte (Alfred `afa7b6fd`,
  Lucius `50f182f4`). Hermes added no keys: there is no `_default_plugins_installed`,
  `_config_version` is still 54, and `plugins/` still holds holographic only.
- **Gateways.** They reloaded under launchd (Alfred 49064 → 52291, Lucius
  15026 → 52739), and both argvs carry `--external-supervisor`.
- **Startup.**
  - Slack Socket Mode reconnected for both.
  - Lucius's MCP servers re-registered: google 9 tools, github 30.
  - Plugin discovery: 63 found, 58 enabled.
  - The logs show no warning about the new keys or about `mobile_device`.
  - The one security-audit warning (SSH password authentication) was already
    there before.
- **Jobs.** Both `jobs.json` files are unchanged (`7e2923ef`, `7812dee5`), and
  all five next runs are the same.
- **Resolver.** The live rerun matches the morning baseline for every row and
  job. The deny lists now include `mobile_device`.
- **Watchdog.** The first pass after the restart (16:46:26) pushed up.

**C0b, proposed 2026-12-15 after the rehearsal. Not committed or deployed.**

1. **The pin is a commit plus a tag.** Each agent gets `hermes_commit`: Alfred
   `8fc0374447…` (v0.23.4), Lucius `a428f5344f…` (v0.23.5). Every agent run reads
   `git rev-parse HEAD` and `git tag --points-at HEAD`, and passes only when HEAD is
   `hermes_commit` and the tags include `hermes_version`. This check passes live on
   both agents today, and a wrong pin fails with its message.
2. **An upgrade block, `roles/hermes_host/tasks/upgrade.yml`.** It runs only when
   the checkout is off the pin and the run has `-e hermes_allow_upgrade=true`, and
   never in check mode. A check run with that flag says "would upgrade" and carries
   on, so `--diff` shows the config change. In order:
   - **Timing guard**, on the Mini's clock: never 07:00–08:15, never Sunday 17:00
     to Monday 08:15.
   - **Forward-only check.** The current HEAD must carry a `v*` release tag older
     than the target, and the target commit must have an installer checksum listed.
   - **Stop the gateway:** `launchctl bootout`, then wait until no `gateway run`
     process of the agent's user is left.
   - **Backup, made by the role,** so it cannot be skipped. It goes to
     `/var/db/hermes-upgrade-backup/<user>-<YYYYmmdd-HHMM>.tgz`, root 0700/0600,
     with `.hermes` plus Alfred's `.hermes-state`, all while the gateway is stopped.
     The role then verifies it: a full `tar -tzf` listing must contain
     `config.yaml`, `cron/jobs.json` and the checkout's `.git`, and it writes
     `.sha256`, `.list` and `.from` (the old tag and commit) beside it. This
     replaces C1's separate manual stop, so the gateway is down once.
   - **Run the installer from the target commit.** It is fetched from
     `raw.githubusercontent.com/…/<commit>/scripts/install.sh` and checked against
     `hermes_install_script_sha256`; v1.0.3's is `834210f0…`, the same file as the
     tag's copy that was rehearsed. It runs as the agent with
     `--non-interactive --skip-computer-use --commit <sha>`, logging to
     `~/.hermes/logs/upgrade-<stamp>.log`.
   - **`hermes config check`, then `hermes pm install chromium`.**
   - **Read back** the commit and tags.
   - **Start the gateway** with `launchctl bootstrap`, only if the pin was reached.
     Otherwise it stays down and the run stops at the pin check.
   - **Print** the backup's checksum and the exact rollback commands.

   The rest of the agent run then writes config.yaml, the SOUL blocks, skills and
   the plist, and ends with the **toolset guard** (every row and job against
   `expected_toolsets`, read from the upgraded code).
3. **The `voice` block in the template** renders when `config_version >= 58`. At
   54, both agents' renders are byte-identical to the live files (`afa7b6fd`,
   `50f182f4`). At 58, the diff is exactly what the migration wrote, so the first
   deploy after the upgrade does not change config.yaml.
4. **A fresh install passes `--commit {{ hermes_commit }}`,** so a rebuild lands
   on the pin instead of the latest release.

**The upgrade itself is then one commit per agent** in `hermes.config.yml`:
`hermes_version: v1.0.3`, `hermes_commit: 0d1146454c1f98757ec420f14ab480c29dc8367e`,
`config_version: 58`. `expected_toolsets` is unchanged, because the rehearsal
resolved every row and job identically.

**Commands, Alfred first.** Run from the repo on the controller, in Alfred's own
subshell. Any sudo prompt is the Mini's.

```bash
ssh <mini> 'sudo ls -la /Users/hermes/.hermes/cron/'           # jobs before
```

```bash
( read -rsp "Alfred token: " OP_SERVICE_ACCOUNT_TOKEN; echo; export OP_SERVICE_ACCOUNT_TOKEN
  ansible-playbook hermes-host.yml --tags agent --check --diff -e hermes_allow_upgrade=true )
```

```bash
( read -rsp "Alfred token: " OP_SERVICE_ACCOUNT_TOKEN; echo; export OP_SERVICE_ACCOUNT_TOKEN
  ansible-playbook hermes-host.yml --tags agent --diff -e hermes_allow_upgrade=true )
```

```bash
ssh <mini> 'sudo ls -la /Users/hermes/.hermes/cron/'           # jobs after
```

Lucius is the same with `-e hermes_agent=lucius`, `/Users/lucius`, and his own
token in his own subshell, a day later. The gateway is down for about 6 to 8 minutes:
the backup takes about 5, the installer 1.5 (rehearsal), plus the checks.

**Rollback, one agent** (C5). The run prints these with the real stamp:

```bash
sudo launchctl bootout system/com.titanmanor.hermes-gateway
sudo mv /Users/hermes/.hermes /Users/hermes/.hermes.failed-<stamp>
sudo mv /Users/hermes/.hermes-state /Users/hermes/.hermes-state.failed-<stamp>   # Alfred only
sudo shasum -a 256 -c /var/db/hermes-upgrade-backup/hermes-<stamp>.tgz.sha256
sudo tar -C /Users/hermes -xzpf /var/db/hermes-upgrade-backup/hermes-<stamp>.tgz
sudo launchctl bootstrap system /Library/LaunchDaemons/com.titanmanor.hermes-gateway.plist
```

Then `git revert` the pin commit, and deploy `--tags agent` without the flag. The
pin check passes against the restored checkout, and the guard reruns. For Lucius,
use `com.titanmanor.lucius-gateway`, `/Users/lucius` and his archive, with no
`.hermes-state`.

### C1. Backups first, before touching either agent

As root on the Mini, one agent at a time, with that agent's gateway stopped so
`state.db`, `kanban.db` and `memory_store.db` are consistent. Each home is about
4.8 to 4.9 GB, and the disk has 93 GB free.

```bash
sudo install -d -o root -g wheel -m 0700 /var/db/hermes-upgrade-backup
sudo launchctl bootout system/com.titanmanor.hermes-gateway
sudo tar -C /Users/hermes -czf /var/db/hermes-upgrade-backup/hermes-YYYYMMDD.tgz .hermes .hermes-state
sudo launchctl bootstrap system /Library/LaunchDaemons/com.titanmanor.hermes-gateway.plist
```

```bash
sudo launchctl bootout system/com.titanmanor.lucius-gateway
sudo tar -C /Users/lucius -czf /var/db/hermes-upgrade-backup/lucius-YYYYMMDD.tgz .hermes
sudo launchctl bootstrap system /Library/LaunchDaemons/com.titanmanor.lucius-gateway.plist
```

```bash
sudo chmod 0600 /var/db/hermes-upgrade-backup/*.tgz
sudo shasum -a 256 /var/db/hermes-upgrade-backup/*.tgz
sudo tar -tzf /var/db/hermes-upgrade-backup/lucius-YYYYMMDD.tgz .hermes/google-credentials >/dev/null && echo creds-in-backup
```

- Lucius's archive includes `google-credentials` (refresh tokens) and `.env`,
  which is why the directory is root-owned 0700 and the files 0600.
- Each archive holds the full home, `hermes-agent/` and `tools/` included, so a
  restore needs no network.
- Also record `git -C ~/.hermes/hermes-agent rev-parse HEAD` for each agent.

**Restore (one agent):**

```bash
sudo launchctl bootout system/<label>
sudo mv /Users/<user>/.hermes /Users/<user>/.hermes.failed-YYYYMMDD
sudo tar -C /Users/<user> -xzpf /var/db/hermes-upgrade-backup/<user>-YYYYMMDD.tgz
sudo launchctl bootstrap system /Library/LaunchDaemons/<label>.plist
```

`-p` keeps owners and modes, and tar restores the old checkout at its old commit.
Then set the role's pin back to the old version, so the next deploy doesn't
re-upgrade.

### C2. Rehearsal off to the side

On the Mini, as a **scratch macOS user** (not `hermes` or `lucius`), with its own
home and its own checkout at v1.0.3:
- Use the same vendored toolchain versions and copies of both agents' `config.yaml`
  and `cron/jobs.json` (Slack disabled in the copies, no `.env`, no tokens).
- Skills and the Holographic plugin at its pin.

No gateway connects to Slack. Prove:

1. **Resolution.** Every row and job matches the A1 table, with the C0 keys in
   place. With Hermes Mobile installed by hand into the scratch home, its toolset
   appears in the open rows and `mobile_device` in the deny list removes it. With
   `allow_lazy_installs: false`, a gateway start installs nothing
   (`_default_plugins_installed` absent, `plugins/` unchanged).
2. **Cron parsing.** `hermes cron list` shows all five jobs unchanged, and
   `jobs.json` is byte-identical after a load and save.
3. **Plugin load.** `hermes plugins list` shows holographic active, its
   dependencies import, and `hermes doctor` is clean.
4. **Watchdog.** Run one job through `hermes cron run` with delivery off (or
   against a dead channel), then run the watchdog `--dry-run --logs-root` on the
   scratch logs and check it classifies the run.
5. **Config and listeners.** Loading the v54 copies migrates them to v58, and
   the diff is the one in B4. `lsof -iTCP -sTCP:LISTEN` shows only the one
   loopback port.
6. **The C0 keys on the old version.** v0.23.4 and v0.23.5, given the C0
   template, start without warnings. That covers the new top-level keys,
   `plugins.disabled` naming plugins they don't have, and `mobile_device` in the
   deny list. With `allow_lazy_installs: false`, the Anthropic provider and
   Holographic still load, and an explicit `hermes pm install` of Chromium works.

Remove the scratch user and its home afterwards.

**Rehearsed 2026-12-15, 09:25–09:47, as scratch user `hrehearse` (UID 599, hidden,
not an admin). The user and its home are deleted.** Both agents' configs were the C0a
renders, with Slack off and every chat ID blanked, and there was no `.env`. Their
`jobs.json` files were copied from the live ones: Alfred's in `~/.hermes`, Lucius's
in a second home, `~/.hermes-lucius`. The path is Alfred's real one, done the way
C0b does it:

- v0.23.4 was installed by commit (`install.sh --commit 8fc03744…`, from the tag).
- Holographic was added at `715cee5b`.
- Then `install.sh --commit 0d114645…` at the v1.0.3 tag ran over that checkout,
  then `hermes config check` and `hermes pm install chromium`.

The upgrade itself took 90 seconds.

| Check | Result |
|---|---|
| 1. Resolution | The toolset guard (the role's own script and code path) gave every row and job of both profiles exactly as expected, before and after, on the 0.23 and 1.0 layouts. Plugin toolset keys stayed `['a2a']`. Nothing was installed by the install, the upgrade or three gateway boots: `plugins/` held holographic only, its listing hash and `config.yaml` were the same before and after a boot, and there was no `_default_plugins_installed`. *Not done:* installing Hermes Mobile by hand to watch `mobile_device` remove it. Running that plugin's code was refused in phase 1, and its toolset name was confirmed by reading the source instead (A1). |
| 2. Cron parsing | `hermes cron list` showed all five jobs on both versions, and both `jobs.json` files were byte-identical after the upgrade and after `cron list` (Alfred `a49e6bc2`, Lucius `55038b7c`). |
| 3. Plugin load | On v1.0.3: "Memory provider 'holographic' registered (2 tools)" and "activated". Its dependencies survived the upgrade's dependency sync. `hermes doctor` has the same two failures on both versions, both from the scratch account (no API key, no Docker socket). The upstream npm audit warnings that 0.23.4 showed are gone. |
| 4. Watchdog | Three runs were made with the scratch gateway up. The deployed `hermes-watchdog.py` (sha `1973f763`, same as the repo) ran with `--dry-run --no-push` against the logs v1.0.3 wrote. A failed run (local model below Hermes's 64k context minimum) was flagged "job failed", would rerun. A completed run (`qwen3-14b-64k`) was clean. No state was saved. |
| 5. Config and listeners | Both copies were migrated 54 → 58. The diff is exactly B4: `_config_version: 58` plus `voice: voice_chat_mode: chained`, nothing else. With `--external-supervisor`, the gateway listened on one loopback ephemeral port only and stopped cleanly on TERM. |
| 6. C0 keys on the old version | v0.23.4 under the C0 template: no warning about any new key, `plugins.disabled` or `mobile_device`, and the guard was clean. Production has run v0.23.4 and v0.23.5 with them since 2026-12-14 (C0a). With lazy installs off, the v1.0.3 installer still installed Chromium 1254 itself (beside 1248), and an explicit `hermes pm install chromium` then exited 0. |
| C1/C5 restore | The upgraded scratch home (5.2 GB) was tarred, deleted and untarred. The hash over every non-log file was identical (`56f14aaf…`). The restored home's guard, `cron list` and `doctor` matched, and its gateway booted. The tar took several minutes, so a real backup takes the gateway down for about 5 minutes. |

**Found by the rehearsal:**

- **The C0a version check would have failed the upgrade.** On v1.0.3,
  `git describe --tags --exact-match` prints `canary.20261212T203744Z-v1.0.3`,
  because that commit also carries `rc.1-v1.0.3` and `v1.0.3`. C0b checks
  `rev-parse HEAD == hermes_commit` and `hermes_version in tag --points-at HEAD`.
- **`hermes cron run` needs a running gateway on both versions.** With none it
  books "GatewayUnavailableError: service_manager_unavailable" and sends nothing.
  The help text ("on the next scheduler tick") is stale: with a gateway up, the call
  is synchronous on both versions (`hermes_cli/cron.py`, the `run` branch, the same
  code). The watchdog's rerun runs while the launchd gateway is up, so it is
  unaffected.
- **Watchdog blind spot, already there on v0.23.5.** A run that Hermes refuses
  before dispatch, such as one with no provider credential, logs only
  "Job '<name>' (ID: …): BLOCKED by pre-dispatch config validation" at WARNING
  (`cron/scheduler.py:1650`; 1679 on v0.23.5), with no "failed:" line. The watchdog
  counts it as "still running" and pushes up. A lost API key would stop a job
  without any alert.
- **A fresh install of Holographic at our pin is now blocked.** Hermes's
  install-time scan accepts a "caution" verdict only for a tree at the live
  catalog's reviewed pin (`hermes_cli/plugins_cmd.py`, `_scan_plugin_tree`).
  715cee5b was that pin when both agents installed it (Nov 28–29). The catalog now
  pins 0.41.0, so `plugins install holographic --ref 715cee5b…` says "BLOCKED:
  community source + caution verdict, 154 findings; use --force". The live agents
  are unaffected (the task runs only when the plugin is missing), and so is the
  upgrade. A rebuild would stop at that task. The rehearsal installed it with
  `--force`, in the scratch user only. The tree was identical to Lucius's live one
  except for `.hermes-catalog.json`.
  **Decided 2026-12-16:** a rebuild keeps failing loudly. The role checks the
  plugin list after the install and stops with the reason, and the reviewed
  `--force` is a manual step ("Holographic on a rebuild" in `hermes-host.md`).

### C3. Order: Alfred first

- **Alfred has fewer moving parts.** He has no MCP and no OAuth, and his jobs are
  read-only shell commands. A regression shows up in the morning digest, where the
  watchdog already reruns or warns.
- **Lucius goes second, once the mechanics are proven.** He holds the sensitive
  pieces: mail through the Google MCP server, the GitHub token and the
  allow-lists.
- **Alfred's version gap is larger** (v0.23.4), so his run also proves the longer
  migration path.

Per agent:
1. Back up (C1).
2. Upgrade with `-e hermes_allow_upgrade=true`, in that agent's own subshell and
   with that agent's token only.
3. Run the post-upgrade checks (C4).
4. Run each job manually.
5. Leave it a full day, including at least one scheduled 07:30 run, before
   starting the other agent.

### C4. Post-upgrade checks, per agent

1. `git rev-parse HEAD` is `0d1146454c…` and `git tag --points-at HEAD` lists
   `v1.0.3` (not `describe`: see C2). `_config_version` is 58,
   with the diff against the backup read.
2. The resolver script, run live, gives every row and job exactly as in the A1
   table. `mobile_device` is absent and no new plugin toolset key appears.
3. `hermes doctor` and `hermes plugins list`: holographic is active, and nothing
   new is installed or enabled. `_default_plugins_installed` is absent from
   `config.yaml`.
4. `lsof -nP -iTCP -sTCP:LISTEN -a -u <user>` shows the one loopback port and
   nothing else.
5. `launchctl print system/<label>` shows a single gateway under launchd, and
   `ps` shows its argv carrying `--external-supervisor`.
6. Run each job manually (`hermes cron run <id>`):
   - Alfred: morning-digest and release-watch.
   - Lucius: morning-check, morning-brief and github-weekly.
   - Read each post in Slack. Check the formatting and links, and that
     morning-brief made no memory write.
7. Watchdog `--dry-run --since '<upgrade time>'` classifies every manual run as
   clean. Then the next real pass pushes up.
8. Alfred only: render the skill and SOUL block and compare byte for byte with the
   deployed copies. Read the stored digest prompt back against
   `hermes-jobs/morning-digest.md`.
9. Lucius only:
   - The Google MCP server lists both accounts' tools.
   - GitHub MCP lists only the `tools.include` set.
   - morning-brief's dismissals still apply.

### C5. Rollback

If any C4 check fails and the fix isn't obvious:
1. Restore that agent from C1 (the restore block above). Data written since the
   upgrade (sessions, memory, job state) is lost.
2. Set the agent's pin back.
3. Rerun the resolver and run one job manually to confirm the old version is back.

Don't use `hermes update` or a checkout of the old tag as the rollback: the old
code would run against migrated state.

### C6. Timing

- Never 07:20 to 08:10: the digest is 07:30 and release-watch 07:45 on Monday.
- Never the evening before a Monday: release-watch and github-weekly.
- Proposed:
  - **C0 role changes:** any weekday after 08:10.
  - **Alfred:** a weekday morning after 08:10, e.g. Tue 2026-12-15 or Wed 12-16.
    The next morning's 07:30 digest is the first scheduled run.
  - **Lucius:** no earlier than a day after Alfred, e.g. Thu 12-17 or Fri 12-18
    after 08:10. Both upgrades finish before Fri 12-18 evening, so Mon 12-21
    (release-watch and github-weekly) is the first Monday on v1.0.3, not an
    upgrade day.

## D) Done

### D1. Alfred upgraded, Wed 2026-12-16 10:14

The watchdog with the pre-dispatch classes (PR #2, script sha256 `9bc86bac6c0b562c…`)
went out first, at 09:33 (`--tags watchdog`, Alfred, `ok=11 changed=1`). Its first
pass, at 09:33:34, exited 0 and pushed up.

Then Alfred went, in his own subshell with his token only. The check run
(`--tags agent --check --diff -e hermes_allow_upgrade=true`) reported "would
upgrade alfred from 8fc03744 (rc.2-v0.23.4 v0.23.4) to v1.0.3". Its only diff was
`_config_version` 54 to 58 plus the `voice` block, and the guard found no
differences. The real run used the same command without `--check`, and ended
`ok=50 changed=8 failed=0`.

- **Downtime:** the gateway stopped at 10:14:59 and Slack reconnected at 10:20:57,
  so about 6 minutes. Most of it was the tar.
- **Backup:** `/var/db/hermes-upgrade-backup/hermes-20261216-1014.tgz` holds 239,350
  entries in 1.5 GB, sha256 `11c6f530057c555e…`. Its `.from` file records 8fc03744.
- **Installer:** install.sh came from the pinned commit, with its checksum checked.
  `config check` listed only three unset optional variables. `pm install chromium`
  succeeded. The installer's log is `~/.hermes/logs/upgrade-20261216-1014.log`.
- **SOUL, skills, secrets, config template:** all `ok`, not changed. Hermes's
  migration had already written the same v58 file the template renders.

C4 results:

| Check | Result |
| --- | --- |
| 1. Pin and config | HEAD is `0d1146454c…`, and the tags at HEAD include `v1.0.3`. `_config_version: 58`. The diff against the backup's `config.yaml` is exactly the migration. `cron/jobs.json` is byte-identical to the backup's. |
| 2. Resolver | The guard in the same run: no differences, no resolver warnings. |
| 3. Plugins, doctor | `plugins list --no-bundled` shows only `holographic`, enabled, at catalog `715cee5b`. `plugins/` holds only `holographic`. There is no `_default_plugins_installed`. `doctor` from a login shell flags Docker as not running, because that shell has no `DOCKER_HOST`. With the gateway's `DOCKER_HOST` that line and the `file` warning go away. What is left is `a2a`, `browser-cdp`, `image_gen`, `tts` and `video_gen` "system dependency not met". There is no v0.23.4 doctor output to compare these against, and neither job uses those toolsets. |
| 4. Listeners | The gateway listens on one loopback port. Every other listener for this user is Ollama or the Podman VM, as before. |
| 5. launchd | One gateway under launchd. Its argv carries `--external-supervisor`. Lucius's gateway kept its PID throughout. |
| 6. Manual runs | `cron run` morning-digest took 23 s and release-watch 33 s. Both returned rc 0 and were delivered. Holographic "registered (2 tools)" and "activated" in both. Startup warnings (SSH password auth, the Docker output-mount note) are the same as on the v0.23.4 boot of 12-14. |
| 7. Watchdog | A dry run since 10:14 classed both runs as clean. The dry run also appends its summary line to the real log, which is harmless but worth knowing. |
| 8. SOUL, skill, prompts | The deploy's SOUL, skill and config tasks were all `ok`. The stored prompts are unchanged, since `jobs.json` matches the backup. |

The first scheduled run on v1.0.3 is Thu 12-17 07:30 (morning-digest). Lucius
stays on v0.23.5 until that has run cleanly.

Later results: the real watchdog pass at 10:28:36 saw "2 clean" and pushed up. The
first scheduled run on v1.0.3, Thu 12-17 07:30, said "All clear: 20/20", was
delivered on time, and the watchdog stayed up.

### D2. Lucius upgraded, Thu 2026-12-17 10:32

Started after Alfred's clean 07:30 digest, in Lucius's own subshell with his token
only. Alfred was untouched: his gateway kept PID 611, and his `config.yaml`, SOUL.md
and `jobs.json` (job identity and stored prompts) hashed the same before and after.

Before the run, at 10:23, the baselines went to a root-only directory on the Mini
(`/var/db/hermes-upgrade-backup/<agent>-baseline-20261217/`). They hold copies of
`config.yaml`, SOUL.md, MEMORY.md and `jobs.json`, plus hashes of each SOUL block,
each job's identity and each stored prompt. The guard reported no differences for
either agent.

The check run (`--tags agent --check --diff -e hermes_agent=lucius
-e hermes_allow_upgrade=true`, `ok=29 changed=2`) reported "would upgrade lucius
from a428f534 (rc.1-v0.23.5 v0.23.5) to v1.0.3". Its only diff was
`_config_version` 54 to 58 plus the `voice` block. The second change was the
gateway-restart handler, which check mode only simulates: the PIDs didn't change.
The real run used the same command without `--check`, and ended
`ok=51 changed=7 failed=0`.

- **Downtime:** the gateway stopped at 10:32:27 and Slack reconnected at 10:38:40,
  so about 6 minutes.
- **Backup:** `/var/db/hermes-upgrade-backup/lucius-20261217-1032.tgz` holds 239,313
  entries in 1.6 GB, sha256 `d2918a55620c6a98…`, and is root-only 0600. Its `.from`
  file records a428f534. It holds `google-credentials/` (both accounts), `.env` and
  `memories/`.
- **Installer:** install.sh came from the pinned commit, with its checksum checked.
  `config check` listed only three unset optional variables, as for Alfred. `pm install
  chromium` succeeded. The template diff was empty, since Hermes's migration had
  already written the same v58 file.

C4 results, checks 1 to 5:

| Check | Result |
| --- | --- |
| 1. Pin and config | HEAD is `0d1146454c…`, and the tags at HEAD include `v1.0.3`. `_config_version: 58`. The diff against the backup's `config.yaml` is exactly 54 to 58 plus `voice.voice_chat_mode: chained`, so the allow and deny lists are as before. |
| 2. Plugins, listeners, launchd | `plugins list --no-bundled` shows only `holographic`, enabled, at catalog `715cee5b`. The bundled list is identical to Alfred's. `plugins/` holds only `holographic`. There is no `_default_plugins_installed`, and `allow_lazy_installs: false` is still set. There is one loopback listener (the gateway). One gateway runs under launchd (`runs = 1`, parent PID 1), and its argv carries `--external-supervisor`. |
| 3. Toolset guard | No differences, on the 1.0 layout. The slack and cron rows are `clarify, github, memory, session_search, skills, todo, web`, with no google. morning-check gives `web`, github-weekly `mcp-github, web`, and morning-brief `mcp-google`. No resolver warnings. |
| 4. MCP | google registered 9 tools and github 30. Both tool lists are identical to the 12-16 boot's. github keeps `X-MCP-Readonly: "true"` and the same `X-MCP-Toolsets`. Both Google credential files are still 0600 and still hold a `refresh_token`. |
| 5. Files | SOUL.md is byte-identical to the backup, so the preferences and boundaries blocks are unchanged. MEMORY.md is byte-identical, with its 2 entries. `gateway.message_timestamps.enabled: true`. `jobs.json` is byte-identical to the backup, so all 3 stored prompts are unchanged, and `wrap_response` is false on all 3. |

Startup warnings are the same as Alfred's: SSH password auth, and the slack_bolt
`token` note. `errors.log` since the upgrade holds only those and the shutdown line.

Checks 6 to 8:

| Check | Result |
| --- | --- |
| 6. Slack | In a DM, "What time does my message say?" got the message's send time back in CST, so `message_timestamps` works. "Run uname -a" got a refusal: Lucius said he has no shell or terminal tool, and listed web, memory, skills and read-only GitHub. No warnings or errors in either log. |
| 7. Manual runs | One at a time, each rc 0, delivered to Slack through the live adapter, with Holographic activated and nothing in `errors.log`. **morning-check** took 9 s and used only `web_search` and `web_extract`. **morning-brief** took 1 m 40 s and called only `mcp__google__*` tools, on both accounts. It listed the overdue Engagement Manager promise, never mentioned the dismissed referral, and ended "Left out as done or ignore: 1", as the v0.23.5 runs did. Both accounts' tokens refreshed ("Credentials refreshed successfully" twice); the files were rewritten 0600 and kept `refresh_token`. It made no memory write: MEMORY.md and `memory_store.db` are unchanged. It listed a Google Cloud budget alert from a newer thread than the dismissed billing alert, as the 07:42 v0.23.5 run did. **github-weekly** took 1 m 25 s and called only read-only GitHub tools (`list_commits`, `list_pull_requests`, `actions_list`, `list_releases`, `list_dependabot_alerts`). |
| 8. Watchdog | The real pass at 10:50:05 classed morning-check and morning-brief as "2 clean", and the one at 10:55:05 classed github-weekly as "1 clean". Both pushed up, and the watchdog's last exit code is 0. A dry run with `--since` skips runs already in the state's `handled` set, so it counts only runs that no real pass has seen yet. |

After the runs, Alfred's hashes and job identities still matched the 10:23 baseline
and his gateway was still PID 611. Lucius's `jobs.json` changed only in run-state
fields: the job identity and prompt hashes are as before.

Both agents are on v1.0.3. The first scheduled runs for Lucius are Fri 12-18:
morning-check at 07:35 and morning-brief at 07:40. Mon 12-21 (release-watch,
github-weekly) is the first Monday on v1.0.3.

