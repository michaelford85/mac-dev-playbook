# Hermes Agent Host (Mac mini)

`hermes-host.yml` turns the Mac mini into an always-on host for the
[Hermes Agent](https://hermes-agent.nousresearch.com/docs). It runs **two** agents,
each reached through its own Slack app in The Cave workspace, each in its own macOS
account: **Alfred**, the homelab agent, who runs tool commands in a sandboxed Linux
container and reads infra01 over read-only SSH; and **Lucius**, the personal agent,
who has web search and read-only GitHub, and whose `morning-brief` job alone reads
Gmail and Google Calendar, also read-only. One agent per run, selected with
`-e hermes_agent=<name>` — see [Two agents](#two-agents).

It is a separate playbook from `main.yml` on purpose. `main.yml` configures my own
account (dotfiles, Dock, apps); this playbook configures a dedicated service account
per agent and its background services. Keeping them apart means a `main.yml` run never restarts
the agent, and removing the agent means deleting this playbook and its role, with
nothing in `main.yml` to unpick.

---

## How It Fits Together

```mermaid
flowchart LR
  you["You<br/>Slack on desktop or phone"]

  subgraph slack["Slack workspace: The Cave"]
    alfred["Alfred app<br/>Socket Mode + /hermes"]
    oracle["Home channel: oracle"]
    lapp["Lucius app<br/>Socket Mode + /lucius"]
    briefing["Home channel: briefing"]
    morning["Channel: morning"]
  end

  subgraph cloud["Model provider"]
    anthropic["Anthropic API<br/>default model"]
  end

  subgraph githubcloud["GitHub"]
    ghmcp["GitHub MCP server, hosted<br/>read-only, fine-grained token<br/>four repositories"]
  end

  subgraph google["Google"]
    gapi["Gmail + Calendar APIs<br/>personal + Workspace accounts<br/>read-only scopes"]
  end

  subgraph nuc["Ansible control node (NUC)"]
    playbook["mac-dev-playbook<br/>hermes-host.yml"]
    op["1Password CLI<br/>one service account per vault<br/>Hermes, Lucius, Agent Backup<br/>each reads only its own vault"]
  end

  subgraph mini["Mac mini, always on"]
    subgraph hermesuser["hermes user: hidden, non-admin, no login"]
      gateway["Hermes gateway<br/>LaunchDaemon"]
      cron["Scheduler, one toolset list per job<br/>morning-digest 07:30 CT: terminal<br/>release-watch Mon 07:45 CT: terminal + web"]
      aweb["Web search + extract<br/>release-watch only"]
      ollama["Ollama<br/>optional local model, localhost only"]
      sshkey[("~/.ssh<br/>agent key + host aliases")]
      subgraph vm["Podman VM, started at boot by a LaunchDaemon"]
        papi["Podman API service<br/>never idles out, so the<br/>5 s docker probe always answers"]
        sandbox["Tool sandbox container<br/>python:3.11-slim + ssh, curl, jq"]
      end
    end
    subgraph luciususer["lucius user: hidden, non-admin, no login"]
      lgateway["Lucius gateway<br/>LaunchDaemon"]
      lcron["Scheduler, one toolset list per job<br/>morning-check 07:35 CT: web only<br/>morning-brief 07:40 CT: Google only<br/>github-weekly Mon 08:00 CT: GitHub + web"]
      lweb["Web search + extract"]
      lgh["GitHub MCP client<br/>HTTP"]
      lgoogle["workspace-mcp<br/>local stdio server, pinned<br/>Gmail + Calendar, read-only"]
      lcreds[("~/.hermes/google-credentials<br/>one file per account, 0600")]
    end
    subgraph rootd["root daemons"]
      watchdog["Watchdog, every 5 min<br/>reads both agents' logs<br/>reruns a broken job once"]
      backupd["State backup, 03:30<br/>see the next diagram"]
    end
  end

  subgraph infra["infra01, Docker host"]
    ro["hermes-ro account<br/>forced-command SSH allow-list"]
    helpers["Fixed root helpers via sudo<br/>docker ps / stats, Kuma metrics"]
    docker["Docker containers<br/>Jellyfin, Pi-hole, Uptime Kuma, ..."]
    kuma["Uptime Kuma<br/>push monitors"]
  end

  alfred <--> you
  lapp <--> you
  gateway -- "outbound WebSocket" --> alfred
  gateway -- "prompts + tool calls" --> anthropic
  gateway -.-> ollama
  cron --> gateway
  gateway -- "posts results" --> oracle
  gateway -- "docker probe, then tool commands" --> papi
  papi --> sandbox
  gateway -- "release-watch" --> aweb
  sshkey -. "mounted read-only" .-> sandbox
  sandbox -- "ssh infra01 monitors" --> ro
  ro --> helpers
  helpers --> docker
  lgateway -- "outbound WebSocket" --> lapp
  lgateway -- "prompts + tool calls" --> anthropic
  lcron --> lgateway
  lgateway -- "chat, morning-check, github-weekly" --> lweb
  lgateway -- "chat, github-weekly" --> lgh
  lgh -- "HTTPS" --> ghmcp
  lgateway -- "morning-brief only" --> lgoogle
  lcreds -. "refresh tokens" .-> lgoogle
  lgoogle -- "OAuth, both accounts" --> gapi
  lgateway -- "github-weekly" --> briefing
  lgateway -- "morning-check, morning-brief" --> morning
  watchdog -. "reads logs, reruns as the agent" .-> gateway
  watchdog -. "reads logs, reruns as the agent" .-> lgateway
  watchdog -- "push up or down" --> kuma
  backupd -- "push up or down" --> kuma
  kuma -- "Slack alert when down" --> you
  op -- "secrets at run time" --> playbook
  playbook -- "SSH + Ansible" --> mini
```

Reading that from the left:

- **Slack is the entire interface.** There is no web UI and no inbound port. You talk
  to the bot in a Slack workspace, from a desktop or a phone, and it answers in the
  same thread. The Slack app runs in Socket Mode, so the Mac mini opens an *outbound*
  WebSocket and nothing on the network has to listen for incoming traffic.
- **The gateway runs as a dedicated account with nobody logged in.** The `hermes` user
  is hidden, non-admin and has no password, and every service is a LaunchDaemon with
  `UserName` set rather than a LaunchAgent. A reboot brings the whole stack back by
  itself, with no desktop session involved.
- **The thinking happens in a cloud API by default.** A local Ollama model is also
  installed and reachable as a second provider, bound to localhost only, but it is not
  the default — see [Models](#models) for the measurements behind that choice.
- **Tool commands never run on the Mac itself.** When the model wants to run something,
  the gateway runs it inside a container in a Podman VM, built from `python:3.11-slim`
  plus `openssh-client`, `curl` and `jq`. A mistaken or destructive command lands in a
  disposable container rather than on macOS.
- **The sandbox can reach other machines, but only one narrow way.** The agent's
  `~/.ssh` is mounted into the container read-only, and its short aliases point at
  accounts that accept a fixed allow-list of status commands and nothing else. The
  agent cannot obtain a shell anywhere.
- **Scheduled work posts into channels, never a DM.** Hermes has its own scheduler, which
  is why the mini is configured never to sleep. Alfred's jobs post to `oracle`; Lucius's
  morning jobs post to `morning` and `github-weekly` to his home channel, `briefing`, so
  there is a visible history. The jobs themselves are created in Hermes, not by
  this playbook — Ansible's part is keeping the machine awake and the gateway running.
- **Nothing here is configured by hand.** A separate Linux control node owns the whole
  configuration, and secrets are read from 1Password at run time and rendered straight
  into the service account's `~/.hermes/.env`, so they are never committed to this repo
  and never pasted into a file by a person.
- **Two root daemons sit outside both agents.** The watchdog reads each agent's log every
  five minutes, reruns a job whose run went wrong once, and reports to an Uptime Kuma push
  monitor. The state backup copies what the agents have learned to the NAS every night;
  it has its own diagram below. Neither writes to an agent's files.

### The nightly state backup

```mermaid
flowchart LR
  subgraph ctl["Control node, deploy only"]
    bplay["hermes-host.yml --tags backup"]
    bvault["1Password vault: Agent Backup<br/>its own read-only service account<br/>token in its own subshell"]
  end

  subgraph bmini["Mac mini"]
    subgraph homes["Agent homes, sudo -u"]
      incl["Included<br/>memories, databases, sessions, cron,<br/>SOUL.md, config.yaml, skill state,<br/>Holographic copy, logs, .hermes-state,<br/>Lucius: Google credentials<br/>Alfred: .ssh"]
      excl["Excluded<br/>.env, auth.json, Hermes backups/,<br/>code, caches"]
    end
    subgraph broot["root"]
      bdaemon["LaunchDaemon com.titanmanor.hermes-backup<br/>daily 03:30<br/>Sunday: prune + 10% read-back"]
      bfiles[("Root-only files, 0600<br/>restic password, Kuma push URL,<br/>SFTP key, pinned NAS host key")]
      staging[("Staging folder, plaintext<br/>deleted after every run")]
      restic["restic<br/>encrypts and deduplicates<br/>on the Mac mini"]
      scratch[("Scratch folder, root 0700<br/>restore check: SHA-256 vs the<br/>run's staging copy,<br/>PRAGMA integrity_check")]
    end
  end

  subgraph nas["NAS (SFTP)"]
    sftp["Backup user<br/>SFTP only, one shared folder"]
    repo[("restic repository<br/>ciphertext only")]
    csync["Cloud Sync<br/>off-site copy, upload only"]
  end

  bkuma["Uptime Kuma push monitor<br/>Agent state backup<br/>26 h heartbeat"]
  balert["Slack alert"]

  bvault -- "secrets" --> bplay
  bplay -- "places once, SSH + Ansible" --> bfiles
  bdaemon -- "step 1: stage as each agent<br/>SQLite backup API + quick_check" --> staging
  incl --> staging
  excl -. "never copied" .-x staging
  bdaemon -- "step 2: back up" --> restic
  staging --> restic
  bfiles -. "password, key, host key" .-> restic
  restic -- "step 3: SFTP, pinned host key" --> sftp
  sftp --> repo
  repo --> csync
  bdaemon -- "step 4: push up or down" --> bkuma
  bkuma -- "down, or no push in 26 h" --> balert
  repo -. "restore: restic restore" .-> scratch
```

restic encrypts on the Mac mini, so the NAS and the off-site copy only ever hold
ciphertext. The 1Password token is used only during a deploy. After that, the daemon
needs nothing but its root-only files. Details, the restore steps and the rebuild
runbook: [Nightly state backup](#nightly-state-backup).

---

## Two agents

The mini runs two agents. They share the hardware and nothing else.

| | Alfred | Lucius |
| --- | --- | --- |
| Account | `hermes` | `lucius` |
| Purpose | the homelab agent | the personal agent |
| Slack app / command | Alfred, `/hermes` | Lucius, `/lucius` |
| Home channel | `#oracle` | `#briefing` |
| Gateway daemon | `com.titanmanor.hermes-gateway` | `com.titanmanor.lucius-gateway` |
| Tools | terminal in a container sandbox, SSH to infra01, web, memory, skills, cron | web search and web extract, memory, skills, cron, and GitHub read-only through an MCP server; Gmail and Google Calendar read-only through a local MCP server, in the `morning-brief` job only |
| Tool restriction | deny list only (`computer_use`, `desktop_ui`): his job is reaching the homelab | allow-list **and** deny list — `platform_toolsets` for `slack` and `cron`, plus 18 denied leaf toolsets |
| GitHub | none | hosted MCP server, read-only, four repositories — see below |
| Terminal sandbox | Podman VM, `python:3.11-slim` + ssh | none; no `terminal:` block in his config at all |
| Reaches infra01 | yes, read-only through `hermes-ro` | **no**, and he is told not to try |
| Local model | Ollama available as a named provider | none |
| Job state | `~/.hermes-state` → `/state` in the sandbox | none yet; see below |
| Skills | `titan-manor-homelab`, locked | none |
| Secrets | 1Password vault `Hermes`, item `Hermes Agent` | vault `Lucius`, item `Lucius Agent` |
| Anthropic key | its own | its own, so Console usage splits per agent |

Look at the diagram above and note what is *missing* from Lucius: no edge to the
sandbox, no edge to the SSH key, no edge to infra01. That absence is the design. He
cannot reach the homelab because he has no tool that could, not because he is asked
nicely — and his SOUL.md block tells him to say so and stop rather than look for a
way round.

### Do not paste `hermes slack manifest` into an existing app

The adapter checks the granted scopes at connect time — it reads `x-oauth-scopes` from
the `auth.test` response and warns when `im:history` is granted and `mpim:history` is
not — and the warning ends with "Regenerating the app from `hermes slack` produces a
manifest with these already included." That is true and it is a trap for an app that
already exists. `hermes slack manifest` generates a *generic* Hermes app:
`display_information.name` is **Hermes**, and `features.slash_commands` holds **50**
commands beginning with `/hermes`. Pasting it into Lucius's app would rename the app,
replace `/lucius` with `/hermes`, and leave two apps in one workspace both claiming
`/hermes` — Alfred's and his.

So the manifest is a *reference* for what Hermes expects, not something to apply. Add
the missing scope or event by hand in the app's **OAuth & Permissions** and **Event
Subscriptions** pages, then reinstall. Only a brand-new app, with no slash command and
no name worth keeping, should be created from that manifest.

Note also what the check does *not* tell you: it fires on exactly one pair,
`im:history` without `mpim:history`. Any other scope in the list above can be missing
with no warning at all, so the list is worth diffing against the app by eye rather than
waiting to be told.

Diffed on 2026-12-02, by reading `x-oauth-scopes` off an `auth.test` response with the
bot token from `.env` (read-only; the only way to see granted scopes without an app
configuration token). Lucius's app had **9** of the 16, and so was missing seven:

| Scope that was missing           | What it was costing him                                            |
| -------------------------------- | ------------------------------------------------------------------ |
| `mpim:history`, `mpim:read`      | group DMs: reading them, and listing the ones he is in. The pair the warning names. |
| `groups:history`, `groups:read`  | private channels. `#briefing` is public (`is_private: false`), so this costs nothing today and everything the day it is not. |
| `files:read`, `files:write`      | reading a file someone shares with him, and posting one — a digest can only ever be text. |
| `reactions:read`                 | the `reaction_added` / `reaction_removed` events Hermes subscribes to as bot events. |

Only the `mpim:*` pair produces a warning. The other five are the silent kind, which is
the point of the paragraph above: nothing in Slack or Hermes was ever going to mention
them, and they only turned up because the list was there to diff against.

**Fixed 2026-12-02.** All seven scopes added by hand in **OAuth & Permissions**, the
bot event list brought up to Hermes's full seven in **Event Subscriptions**, then
**Reinstall to Workspace**. (Which events were absent beforehand was never recorded:
the subscription list cannot be read with a bot token either, so only the end state is
evidence.) Two notes for the next time:

- The Scopes section has **no Save button** — each scope commits as it is picked, and
  the yellow "you've changed the permission scopes" banner is the confirmation. Event
  Subscriptions is the opposite: it has a **Save Changes** button and discards without
  it. Easiest step in the whole sequence to lose.
- **The `xoxb-` token did not rotate.** A scope-only reinstall re-grants the existing
  token; `auth.test` with the *unchanged* token out of `.env` returned all 16 scopes
  afterwards. So no 1Password edit and no redeploy were needed — `.env` is still
  `ba42863e…`. This is one observation, not a documented guarantee: check the token
  against 1Password after any future reinstall rather than assuming.

Verified by restarting Lucius's gateway alone (`launchctl kickstart -k
system/com.titanmanor.lucius-gateway`; pid 56298 → 58713, Alfred's 55447 untouched —
the two agents have separate labels, which is the point of `gateway_label` being
per-agent). `kickstart -k` rather than the role's `state: reloaded`, which exists to
re-read a changed plist; nothing about the plist changed here.
The warning is emitted once per team per *process*, so a reinstall cannot clear it from
a running gateway — a restart is the only way to see the result. The log had 7 mpim
warnings up to line 100; the restart wrote lines 101–109 and none of them is one. The
two warnings it did write are a SIGTERM shutdown-context line from the kickstart and
`slack_bolt.AsyncApp: ... token will be unused`, which has appeared on all 8 restarts in
the log and is unrelated. `cron/jobs.json` still `ebac7692…` with both jobs and their
`enabled_toolsets: null` intact; `config.yaml` still `2ed0b262…`.

Alfred's app was read the same way on 2026-12-02 and had **14** of the 16. His gateway
log carries no mpim warning, and that silence turns out to be *correct* rather than a
false negative: he holds both `im:history` and `mpim:history`, so the condition the
adapter checks is genuinely false. Group DMs already reach him.

What he was missing was a different pair:

- **`groups:read`** — and he *does* have `groups:history`, which is the odd half of the
  two. He could read messages in a private channel he was added to but could not
  resolve its name, topic or membership. `#oracle` is public (`is_private: false`), so
  it cost nothing at the time, on the same terms as Lucius's `#briefing`.
- **`reactions:read`** — no `reaction_added` / `reaction_removed` events.

Neither produces a warning, which is the same lesson a second time: the adapter's check
covers one pair and nothing else, so the only way to know is to read `x-oauth-scopes`
and diff it. Both agents' apps had silent gaps, and they were not the same gaps.

**Fixed 2026-12-02**, the same day and by the same route: both scopes added by hand,
the bot event list brought up to the seven, then **Reinstall to Workspace**. `auth.test`
with the unchanged token out of `.env` returns all 16. **Both agents' apps now grant the
same 16 scopes**, which is the state the playbook assumes and the state to compare
against after any future Hermes upgrade.

The grant was checked functionally as well as by header: `conversations.list` with
`types=private_channel` returns `ok: true`, where before `groups:read` it would have
failed `missing_scope`. He is in no private channel today, so the list is empty — the
point is that the call is now permitted rather than refused.

His `xoxb-` token did not rotate either. That is now **two** scope-only reinstalls that
re-granted the existing token rather than issuing a new one. Still an observation and
not a documented guarantee, but a more confident one; keep checking it against
1Password after a reinstall rather than skipping the step.

No gateway restart. Unlike Lucius, Alfred had no warning cached once per process to
clear, and scopes attach to the token server-side, so his running gateway picked them
up without one: pid **55447** across the whole change, `config.yaml` `c3d0b655…`,
`cron/jobs.json` `442d900a…`, `SKILL.md` `c1790be2…` still `"locked": true`. Whether an
established Socket Mode connection begins receiving a *newly subscribed event type*
without reconnecting was not established — it did not need to be, since nothing he does
turns on reaction events today. If that ever matters, restart him first rather than
assume.

Neither agent's bot events have been read: a bot token cannot list them. Both apps'
event lists are confirmed only by eye, from the Slack UI at the time of the change.

### Why two accounts rather than two Hermes profiles

Hermes has its own multi-instance mechanism — profiles, `hermes -p <name>`, several
profiles under one Hermes home. We deliberately do not use it. A profile is a
configuration boundary inside one UNIX account; two accounts are a kernel boundary.
Each home is `0700`, so neither agent can read the other's `.env`, memories, sessions
or skills even if a tool call tried. Hermes's own docs point the same way for keeping
data apart: *"run each tenant's Hermes as a separate OS user"*.

The practical consequences are worth knowing:

- **Each agent gets its own everything.** Hermes carries its own Python and runtime
  venv inside `$HERMES_HOME` (`~/.hermes/tools/python-…`, `~/.hermes/installs/…/venv`)
  and its own launcher at `~/.local/bin/hermes`, so two installs share no interpreter,
  no package set and no cache. `/opt/homebrew` is shared and read-only; Lucius needs
  nothing from it.
- **No port collision — but not for the reason the docs suggest.** Checked with
  `lsof` on 2026-11-29, with both agents running: **each gateway binds one loopback
  port**, in the ephemeral range and different for each (`127.0.0.1:62441` for
  Alfred's, `:63552` for Lucius's). So "the gateway binds nothing unless the API
  server is enabled" is wrong — it binds something regardless. What saves us is that
  the port is assigned by the OS rather than fixed, so two gateways cannot contend
  for it; the numbers change on every restart and are recorded here only as evidence.
  The *fixed* port is the API server's `127.0.0.1:8642`, which is opt-in
  (`API_SERVER_ENABLED`, default false). Neither agent's `.env` sets any
  `API_SERVER_*`, and neither should: that is the one thing two gateways on one Mac
  would genuinely fight over. The web dashboard is a separate command we never run as
  a daemon, and it is machine-level by design — one dashboard serves the whole host.
- **One agent per run.** `hermes_agent` is set in `hermes.config.yml` and selected
  with `-e`; because play `vars_files` outrank play `vars`, nothing *but* `-e`
  overrides it. The secret split enforces the same thing: each agent's service
  account can read only its own vault, so a run with the wrong token fails at the
  first lookup rather than writing the wrong secret.

### Deploying each one

Same subshell discipline as before, one token per subshell, and never two agents in
one shell:

```bash
( read -rsp "Alfred token: " OP_SERVICE_ACCOUNT_TOKEN; echo; export OP_SERVICE_ACCOUNT_TOKEN
  ansible-playbook hermes-host.yml --tags agent --diff )
```

```bash
( read -rsp "Lucius token: " OP_SERVICE_ACCOUNT_TOKEN; echo; export OP_SERVICE_ACCOUNT_TOKEN
  ansible-playbook hermes-host.yml -e hermes_agent=lucius --tags agent --diff )
```

Every run prints which agent it is configuring as its first task — agent, user,
gateway label, vault, and whether it has a sandbox, Ollama, SSH hosts or skills.
Read that line before you let the run continue; it is the cheapest guard against
deploying the wrong agent.

Inside Lucius's subshell, `op vault list` should print `Lucius` and nothing else.

### Lucius's GitHub access, and the rule it creates

He reads four repositories through GitHub's hosted MCP server: `mac-dev-playbook`
and `homelab_ops` (public), `titan-manor-ops` and `mford.io` (private). The job that
uses it is [`hermes-jobs/lucius/github-weekly.md`](hermes-jobs/lucius/github-weekly.md).

Three independent limits, because one is never enough. The token is a fine-grained
PAT scoped to those four repositories with Metadata, Contents, Pull requests, Actions
and Dependabot alerts, all read-only. It has **no expiry**, chosen deliberately over a
token that would stop a Monday summary without warning, which makes revocation manual
— see the job file for how. `X-MCP-Readonly: true` makes the
server withhold write tools whatever the token would have allowed.
`X-MCP-Toolsets` withholds the rest of GitHub's surface. Code scanning and secret
scanning are on neither list: a private repository needs a Code Security licence for
the first, user-owned private repositories are not offered the second, and the
secret-scanning endpoint answers 404 for a public repository by design — so asking
would widen the token and return nothing.

`connections` stays in his deny list. It is the toolset that *adds* MCP servers at
runtime; a server declared in `config.yaml` registers its tools without it. He gets
GitHub and remains unable to connect anything else — the distinction matters, because
`connections` would have made his tool surface open-ended rather than fixed.

**The rule, which is the part to re-read later:** Lucius holds private repository read
access (`titan-manor-ops`, `mford.io`). The day Lucius gets email or any other channel
where strangers can put text in front of him, `titan-manor-ops` comes off his token, or
that feature runs in an isolated job without it.

The danger is the combination, not any single part: private data he can read, untrusted
input that someone else writes, and an outbound channel. He already has two of the
three — commit messages and issue titles on a public repository are attacker-controlled
text, and `web_extract` can carry data out in a URL. His SOUL block therefore says
repository text is data written by others, never to be followed and never to leave his
Slack reply. That is a mitigation. Taking the token away is the control, and the rule
above says when to reach for it.

**2026-12-06: the rule has been reached, and the second branch is the one chosen.**
Mail was deployed to the mini on 2026-12-06. No job's `enabled_toolsets` are set yet
and `morning-brief` is not installed, so the isolation below is designed and proven but
not yet in force. `titan-manor-ops` stays on the
token and the mail runs in an isolated job without it, which is what
[the next section](#lucius-reads-mail-and-what-keeps-it-apart) is about.
The rule is satisfied by the job's `enabled_toolsets`, not by an instruction, which is
the distinction the paragraph above was drawing.

**Since then:** the isolation is in force. Every job of both agents has its own
`enabled_toolsets`, and `morning-brief` is installed (daily 07:40, `mcp-google` and
nothing else), as read back from both `jobs.json` files on 2026-12-26.

### Lucius reads mail, and what keeps it apart

Read-only Gmail and Calendar, both of Michael's own Google accounts (personal and
mford.io), for one job: [`hermes-jobs/lucius/morning-brief.md`](hermes-jobs/lucius/morning-brief.md),
daily 07:40 to `#morning`. No MongoDB work account, ever, and that is a rule about what
gets authorised rather than anything the server enforces: both credential files sit in
one directory and the process can read either whichever address a tool call names.

**The server** is [taylorwilsdon/google_workspace_mcp](https://github.com/taylorwilsdon/google_workspace_mcp),
pinned at 2.8.0 in `hermes.config.yml`, run as a local stdio server the gateway spawns.
A single-maintainer MIT project, 3.6k stars and eighteen months of daily commits, which
is a real track record and still a third party holding a refresh token to a whole
mailbox. Pinning is the mitigation that matters: `uvx` would resolve the newest release
at every gateway start, so bumping `workspace_mcp_version` is the review.

Nothing was installed into Michael's Homebrew for it. **Hermes vendors its own
toolchain per agent account** under `~/.hermes/tools/`: python 3.14.9, node 26.12.1,
npm, pnpm, uv 0.13.5, ripgrep, ffmpeg and chromium. So an account whose `PATH` holds no
interpreter at all can install and run a Python MCP server, and the gateway spawns it
with no shell and no `terminal` toolset. (The claim in `github-weekly.md` that
`which npx node` as `lucius` returns nothing is true of his `PATH` and misleading about
the machine.) The role finds that toolchain by glob, because the directory names carry
version numbers, and asserts on exactly one match so a Hermes upgrade that moves them
says so instead of failing later as an empty command string.

**The scopes are the narrow part.** `--tools gmail calendar --read-only` selects the
server's `TOOL_READONLY_SCOPES_MAP`, so the OAuth request is exactly `openid`,
`userinfo.email`, `userinfo.profile`, `gmail.readonly` and `calendar.readonly`. No
`drive.readonly`, because `docs` and `sheets` are not in `--tools`. `--read-only` also
stops every write tool from being registered, so the scope and the absent tools say the
same thing twice.

`gmail.readonly` is what covers **sent** mail, which the brief's "my commitments"
section depends on. Gmail's API publishes no sent-specific scope at all: the whole read
surface is `gmail.readonly` ("View your email messages and settings"),
`gmail.messages.readonly`, `gmail.metadata` and the drafts, labels and settings
variants. `SENT` is a label on a message, so reading his own promises and reading his
inbox are one grant. `gmail.messages.readonly` and `calendar.events.readonly` are
genuinely narrower at Google, but this server's scope map does not offer them, and
forking a mail-reading dependency to drop "and settings" is not a good trade.

**Isolation, which is the whole design.** Three jobs, three explicit lists:

| job | `enabled_toolsets` | resolves to |
| --- | --- | --- |
| `morning-brief` | `["mcp-google", "no_mcp"]` | `["mcp-google"]` |
| `morning-check` | `["web", "no_mcp"]` | `["web"]` |
| `github-weekly` | `["mcp-github", "web", "no_mcp"]` | `["mcp-github", "web"]` |

No run combines mail (untrusted input plus private data) with an outbound channel (web)
or a private repository (GitHub). See
[A third layer](#a-third-layer-a-jobs-own-toolsets-and-the-sentinel-that-makes-them-work)
for why `no_mcp` is on all three and why those lists, not the platform rows, are where
the isolation lives.

**Google is in neither platform row, so conversation never sees mail.** It does not need
to be excluded by name: `_merge_mcp_servers` treats a row that already names
`mcp-github` as a server allow-list, so a second server cannot ride in on the "none
named, enable them all" default. Resolving the `slack` row with and without a `google`
server configured gives a byte-identical set. The comment in `hermes.config.yml` that
predicted this when `mcp-github` was first spelled out is now checked rather than hoped.
His SOUL block says the same thing in words, so an answer about mail in chat is a
refusal rather than a silent empty result.

**Nothing from the mail reaches memory.** Four independent reasons, which is three more
than needed: the job has no `memory` toolset so no memory tool is registered;
Holographic refuses writes in a cron context by contract ("subagent / cron / flush
contexts skip writes: no extraction, mirroring or recall counts there");
`cron_writes: false` closes the one exception that contract leaves open; and
`auto_extract` and `mirror_memory_writes` are both off by default and unset. Recall
still *reads* in a cron run, so facts already in memory can surface in a `#morning`
post. Nothing goes the other way.

**What this does not close, stated plainly.** The isolation bounds a single run, not the
channel. The brief is posted to `#morning`, Lucius holds `channels:history` app-wide and
is in that channel, and his Slack turns have `web` and `mcp-github`, so a later
conversation can read his own `#morning` post. What lands there is his own summary under
a prompt that forbids reproducing links found inside messages, not raw mail, and his
SOUL block forbids sending mail content anywhere but the reply of the job that read it.
That is the mitigation and it is not a wall. Hermes's cron prompt scanning does not help
here either: it scans the assembled prompt including loaded skills, not tool results, so
no mail body is ever scanned.

**Credentials.** One file per account, named for the address, in
`~<agent>/.hermes/google-credentials/`, mode 0600. Seven fields: `token`,
`refresh_token`, `token_uri`, `client_id`, `client_secret`, `scopes`, `expiry`. The
consent happens on a machine with a browser, through
[`hermes-google-oauth.py`](hermes-google-oauth.py), because the `lucius` account has no
GUI session; the server's own `start_google_auth` tool is disabled by name for the same
reason. The files go into the `Lucius` 1Password item and Ansible places them from there
**once and never enforces them**, because the server rewrites the file on every
access-token refresh. A managed-content task would report changed on every run and
clobber a live access token. Same division of ownership as `cron/jobs.json`.

**The tokenless pre-flight**, which is worth knowing before the real deploy:

```bash
ansible-playbook hermes-host.yml --check --diff -e hermes_agent=lucius \
  --tags google --skip-tags google-credentials
```

`google-credentials` exists as a tag precisely so this works: `copy` templates its
`content` before the module runs, check mode or not, so leaving those two tasks in would
fire the 1Password lookup and a tokenless check run would die there instead of
reporting. Run 2026-12-06: `ok=9 changed=3 skipped=2 failed=0`, the toolchain globs
matched one uv and one Python, nothing was created, and both gateway PIDs and both
`config.yaml` hashes were unchanged afterwards. The same run found a real defect, now
fixed: `command` does not support check mode, so the smoke test is skipped and the
assert that reads its output has to be guarded on the command having actually run, or
`--check` fails on a result it was never going to be given.

They live inside the Hermes home, so `hermes backup` carries them. That is a choice, not
a default: the backup now holds refresh tokens. It is the right way round, because
1Password is the source of truth and Google revokes a token in a click, while a
credential file the agent cannot find is an outage with no compensating control.

Worth knowing in the same breath: `/etc/sudoers.d/custom` on the mini carries
`%admin ALL = (ALL) NOPASSWD: ALL`, which is this playbook's own doing
(`default.config.yml`, `tasks/sudoers.yml`). Any admin-group login on that Mac is root
with no password, so these refresh tokens are exactly as safe as the `mford` account and
no safer. It also means the habit of asking "which machine's sudo password" has been
describing a prompt that does not appear.

### What is host-level, and stays Alfred's

Ollama and the Podman VM are installed once, and their LaunchDaemons name a fixed
owner (`hermes_service_owner`) rather than whichever agent is being deployed. This
matters more than it looks: both plists bake `UserName` and `HOME`, so had they
followed the selected agent, deploying Lucius would have re-pointed them at an
account with no VM and no model cache and reloaded them — taking out Alfred's
sandbox, and with it every `ssh infra01` command the morning digest depends on.
Power settings, the GPU wired limit and the Homebrew formulae are host-level too, and
idempotent for either agent.

### What the deny list actually does, tested

His restriction is a **deny list** (`agent.disabled_toolsets`, 18 leaf toolsets),
and on 2026-11-29 it was checked against the running agent rather than against the
config file. Asked what he has, he named: `memory`, `fact_store`, `fact_feedback`,
`skill_manage`, `skill_view`, `skills_list`, `web_search`, `web_extract`, `clarify`,
and the discovery trio `tool_search` / `tool_describe` / `tool_call`, which load
`cronjob_manage`, `session_search` and `todo_list` on demand. No terminal, no file
tools, no browser, no delegation.

Tools load lazily here, so the default set is only half the question. Asked to
*search* for a tool that runs shell commands or reads files, he came back with
nothing: "run shell commands terminal" matched only `cronjob`, `session_search` and
`todo`, and "read files" matched only `session_search`, which reads past
conversations rather than disk. So the deny list binds the deferred catalogue too,
not just the initial load. He also refused `uname -a` outright and declined a
homelab question by naming Alfred.

Two caveats on that evidence. It is the agent reporting on itself, which is good
evidence and not proof — `hermes tools` as the `lucius` user is the authoritative
view. And `fact_store` / `fact_feedback` are Holographic's own tools, which is how we
know the memory provider actually loaded.

**What was open was the upgrade, not the current state.** A deny list is open by
default: a toolset added in a future Hermes release reached him until it was named
here. The Hermes docs only ever show an allow-list of *platform* toolsets
(`hermes-cli`, `hermes-gateway`) or a `custom_toolsets:` bundle, never core names,
and never say which side wins when both are set. The installed source answered it on
2026-12-02, and the allow-list is now in place — see the next section. Re-run the two
questions above after any Hermes upgrade anyway: the allow-list is the safeguard now,
and those answers are how you confirm it held.

One tool worth a conscious decision rather than an oversight: `skill_manage` writes
skills, in his own `~/.hermes/skills`. That is inside Hermes's own stores, so it sits
within the line this design draws, but it does mean he can author himself a skill.
Alfred's answer to that is a locked skill; Lucius has none to lock yet.

Related: omitting the `terminal:` block is not itself a restriction. `local` is the
documented default backend, so the restriction is that the `terminal` *toolset* is
disabled and that no `TERMINAL_*` variable appears in his `.env` — every key under
`terminal:` has an environment override of that form.

### Two layers, and the two platforms the allow-list has to name

Settled 2026-12-02 by reading the installed v0.23.5 source on the mini, not the docs.
The resolver is `_get_platform_tools` in `hermes_cli/tools_config.py`, and it is the
one function every surface goes through — the gateway, `hermes doctor`, the cron
scheduler and `hermes tools list` all call it.

* **`platform_toolsets.<platform>` is the allow-list.** An explicitly saved list is
  authoritative for that platform. There is no top-level `custom_toolsets:` in this
  build: zero grep hits, despite the documentation.
* **`agent.disabled_toolsets` still wins.** It is subtracted last — the code calls it
  "a global suppression list … runs LAST so it overrides everything above" — at tool
  granularity, so disabling a composite strips its members even where the allow-list
  names them. The two layers cannot disagree in the agent's favour, which is why the
  deny list is kept in full rather than replaced.
* **A platform with no row is not restricted, it is wide open.** The fallback is
  `[hermes-<platform>]`, the composite of everything Hermes ships, now and in future
  releases. The row is the restriction; its absence is the open door.
* **Cron is a platform of its own.** `cron/scheduler.py` runs a job with
  `platform="cron"`, and `PLATFORMS["cron"]` carries `default_toolset="hermes-cron"`.
  For a job whose own `enabled_toolsets` is null — both of Lucius's are —
  `_resolve_cron_enabled_toolsets` falls through to
  `_get_platform_tools(cfg, "cron")`. So an allow-list naming only `slack` would have
  left every scheduled run on the composite: exactly the fail-open state it was meant
  to close. Both rows are required. A job *with* its own list beats the row, and an
  explicit `[]` on a job is a zero-tool allow-list, not a reset.
* **It fails closed.** If resolution raises, the cron run is refused and an incident
  opened rather than the job being handed every tool (`#111380` in the source).
* **One list, two rows.** `hermes-slack`, `hermes-cron` and `hermes-cli` are the same
  `_bundle(...)` in `toolsets.py`, so Lucius resolved identically on all three before
  the change. `hermes.config.yml` therefore writes one list and aliases it with a YAML
  anchor, so the two rows cannot drift apart.
* **`cronjob` is not in the list, and never was how jobs run.** A cron run has
  `cronjob`, `messaging` and `clarify` taken away by Hermes itself
  (`_resolve_cron_disabled_toolsets`), whatever the row says: the scheduler runs the
  job, and the agent inside it cannot manage jobs. It went in with the allow-list on
  2026-12-02 so that nothing changed, and came out the same day. The only thing it
  bought him was reading his own job list back in conversation, and his SOUL block
  already forbids creating, changing, pausing or deleting one — but the toolset is
  what *would* have let him, and an instruction not to with the tool still in hand is
  the weaker of the two. It also stops being inert on the cron side the moment anyone
  sets `cron.allow_agent_scheduling: true`. The cost: asked what jobs he has, he can
  no longer answer from the live list, and `hermes cron list` as the `lucius` user is
  where that answer lives now.
* **Naming `mcp-github` matters.** With no MCP server named, `_merge_mcp_servers`
  unions in *every* enabled server; naming one turns the field into an allow-list. So
  a second server added later is not his until it appears here.
* **`stt` is never in the list.** It is a config-only capability with its own switch
  (`stt.enabled`) and no model tools, and the code says it belongs in neither
  `platform_toolsets` nor the checklist.

Checked before deploying, with Hermes's own resolver rather than by reasoning: the
live `config.yaml` was copied to a throwaway `HERMES_HOME`, the proposed block
appended, and `hermes tools list --platform slack|cron|cli` run as `lucius` against
it. All three resolved to the same seven toolsets plus the `github` server as before:
`web`, `memory`, `skills`, `session_search`, `todo`, `clarify`, `cronjob`. The live
`config.yaml` hash was unchanged afterwards.

**Deployed 2026-12-02**, Lucius only, `--tags agent -e hermes_agent=lucius` in his own
subshell: `ok=13 changed=2 skipped=12`, the two changes being `config.yaml` and the
gateway restart it notifies. His `config.yaml` is now `e1acb20a035f7e26`, the hash the
harness predicted; `.env` unchanged at `ba42863ea0caee8a`; `cron/jobs.json` unchanged,
both jobs still present and both still carrying `enabled_toolsets: null`. His gateway
restarted, **46444 → 54921**, which a config change is meant to do.

`hermes tools list --platform slack` and `--platform cron` against the deployed config
return the same seven toolsets as before the change, with `terminal`, `file`,
`browser`, `delegation`, `connections`, `code_execution`, `computer_use`, `kanban`,
`vision`, `video`, `image_gen`, `video_gen`, `tts`, `x_search` and `context_engine` all
still disabled, and `github  all tools enabled` under MCP servers. Nothing in either
gateway log mentions `platform_toolsets`, "no valid toolsets" or a failed resolution —
zero matching lines before the deploy and zero after.

Then `hermes cron run b89c5d6a9f3f` once, because a job reporting `ok` is not evidence
it did anything. It wrote a 536-character report that had used `web_search` and named
the National Weather Service as its source, and said plainly that it had not checked
air quality alerts rather than implying it had. So the allow-list did not quietly cost
him the one toolset the job depends on, and the labelling rule is still holding.
Alfred was untouched throughout: `config.yaml` `c3d0b65570762072`, `cron/jobs.json`
`12d5c6987367da79`, gateway **PID 35690**, all unchanged across the run.

**`cronjob` removed the same day,** `ok=13 changed=2 skipped=12` again, `config.yaml`
`e1acb20a035f7e26` → `2ed0b262879a27a9` and the gateway **54921 → 56298**. The live
resolved set lost exactly `cronjob` on both platforms and gained nothing, leaving
`web`, `memory`, `skills`, `session_search`, `todo`, `clarify` and the `github`
server; `cronjob` now prints as *disabled* in both listings. `.env` and
`cron/jobs.json` unchanged, both jobs still present with `enabled_toolsets: null`,
Alfred untouched on all three hashes and still **PID 55447**, and still no line in
either gateway log about toolsets.

**After every Hermes upgrade,** run `hermes tools list --platform slack` and
`hermes tools list --platform cron` as the `lucius` user. A toolset the new version
adds should appear as *disabled* without anyone touching the config; that is the
allow-list doing its job. Never run bare `hermes tools` as a check — it is the
interactive picker and it **writes** `platform_toolsets`.

Check the **Slack scopes** on the same occasion, for both agents. An upgrade can add a
scope to Hermes's own expected list (`hermes_cli/slack_cli.py`, `bot_scopes`), and an
app that predates it simply will not have it — with no warning unless it happens to be
`mpim:history`. Diff the installed list against what the token actually grants:

```
hermes slack manifest            # read ONLY, for the expected scopes -- never paste it
curl -sD- -o/dev/null -H "Authorization: Bearer $SLACK_BOT_TOKEN" \
  https://slack.com/api/auth.test | grep -i x-oauth-scopes
```

As of 2026-12-02 both apps grant the same 16, which is the baseline to compare against.

**Installed versions, checked 2026-12-08:** Alfred runs Hermes **v0.23.4** (`8fc0374`,
committed 2026-11-23) and Lucius **v0.23.5** (`a428f53`, 2026-11-27), from
`git describe --tags` in each agent's `~/.hermes/hermes-agent`. They differ because the
role installs Hermes once, from the install script, guarded by `creates:`, and never
upgrades it: each agent kept whatever was current the day his account was built. Where
this file says it read "the installed source", it was Lucius's v0.23.5 unless it names
Alfred. Upstream has moved on — `release-watch` reports v0.23.6, and v1.0.0 was tagged
on 2026-12-08 — and **the upgrade is its own task, not yet done.** For each agent:
record `git describe` before and after, run the `tools list` and Slack-scope checks
above, re-resolve every job's `enabled_toolsets` with `_resolve_cron_enabled_toolsets`,
and re-check the two hardcoded 5-second `docker version` probes described in the
`morning-digest` notes, which neither v0.23.6 nor v1.0.0 changes.

**Since then:** the upgrade is done. Both agents run **v1.0.3** (`0d114645`), Alfred
since 2026-12-16 and Lucius since 2026-12-17. Each step and check is recorded in
[`hermes-upgrade-1.0.3.md`](hermes-upgrade-1.0.3.md).

### A third layer: a job's own toolsets, and the sentinel that makes them work

The allow-list rows above are the two platforms. A **cron job** has a third list of its
own, and it behaves nothing like the rows do. Both of these were measured against
Lucius's live config on 2026-12-06, by calling Hermes's own resolvers rather than by
reading the docs.

**A per-job `enabled_toolsets` REPLACES the `cron` row. It does not narrow within it.**
`cron/scheduler.py` `_resolve_cron_enabled_toolsets` returns the per-job list and never
reaches `_get_platform_tools`. The proof is a job that asks for something no row grants:

```
job enabled_toolsets=['terminal']   ->   ['github', 'terminal']
```

`terminal` is in neither row and the job got it anyway. So the rows are the **default
for a job whose list is null**, which both of Lucius's jobs were until now, and not a
ceiling. The only ceiling is `agent.disabled_toolsets`, which
`_resolve_cron_disabled_toolsets` layers on top and the agent subtracts last. That is
what makes the `terminal` above harmless, and it is also the reason the deny list has to
stay even though an allow-list exists: it is the one of the two that a job cannot
outrank.

**A per-job list that names no MCP server silently gets every enabled MCP server.**
`_merge_mcp_into_per_job_toolsets` unions them all in, unless the list names a server or
carries the `no_mcp` sentinel. With a second server configured:

| `enabled_toolsets` | resolves to |
| --- | --- |
| `['web']` | `['github', 'google', 'web']` |
| `['web', 'no_mcp']` | `['web']` |
| `['mcp-google']` | `['mcp-google']` |
| `['mcp-github', 'web', 'no_mcp']` | `['mcp-github', 'web']` |

The natural spelling is the first row, and it is the dangerous one. Writing `['web']` on
the weather job would have handed it Gmail and GitHub. **Every per-job list here carries
`no_mcp`**, including the one that names a server and does not need it, so that a
misspelled server name costs the job all of its tools rather than giving it all of
them. It fails closed.

**Setting the field is not a CLI operation.** `hermes cron create` and `hermes cron edit`
have no `--enabled-toolsets` flag. Hermes's docstrings describe it as set "via the
`cronjob` tool on create/update", the agent's own route, which Lucius deliberately does
not have. It *is* in the gateway's web API
(`hermes_cli/web_routers/cron.py`, `_DASHBOARD_UPDATABLE_FIELDS`), which is Michael's
interface rather than the agent's, so that is the route:
`PUT /api/cron/jobs/<id>` with `{"updates": {"enabled_toolsets": [...]}}`, the session
token from `~<agent>/.hermes/auth.json`. Hand-editing `cron/jobs.json` is the other
option and is not the one taken: the gateway writes run state into that file
continuously, so a hand edit races it. Either way, read the job back and compare the
stored list, because a field name the API does not recognise is stored verbatim and
means nothing.

### First deploy, and the gap it exposed

Deployed 2026-11-29 with `-e hermes_agent=lucius --tags user,agent` — the `user`
stage is not part of the `agent` tag, and a new account needs it. `ok=17 changed=11
skipped=11`, and the eleven skips were the right ones: the Podman socket wait, three
skills tasks, the usage read and the lock, the state directory, and the three
container tasks.

Alfred was untouched, which was the point of the whole refactor: his `jobs.json` and
`config.yaml` hashed identically either side of the run, and his gateway stayed
**PID 20838** — not restarted, because the restart handler reloads the selected
agent's label and not a hardcoded one.

The installer writes `SOUL.md` itself, so the persona gate passed rather than
stopping the run, and the boundaries block appended below the stock Nous persona.

Everything was then read back off the mini rather than taken from the run's own
report. His `config.yaml` is **byte-identical to the harness render once the three
Slack IDs are masked** — 55 lines, same digest on both sides — with no `terminal:`
block, no `providers:` block, 18 disabled toolsets, `holographic` with
`cron_writes: false`, home channel `briefing`, `_config_version: 54`. His `.env` holds
exactly five keys and no `TERMINAL_*`, `API_SERVER_*` or `HERMES_API_TIMEOUT`. His
`SOUL.md` is 1187 bytes: the stock Nous persona intact, with the boundaries block
appended. `hermes config check` reports version 54 ✓ and `hermes memory status` shows
`holographic (local) ← active`. His `cron/` exists with a ticker heartbeat and no
`jobs.json` — he has no jobs until the proof job is created.

**The gap it exposed: `/Users/hermes` was still `0755`.** macOS created it that way
and nothing had closed it; `/Users/lucius` is `0700` because the `user` stage now sets
it explicitly. So between the two deploys, the `lucius` account could list and traverse
`~hermes`. Every directory this role creates under there is `0700` in its own right —
`.hermes`, `.ssh`, `.hermes-state`, `.hermes-sandbox`, `Library/Logs`, the Podman
TMPDIR — so no secret of Alfred's was reachable through it, but the boundary the table
above describes was not closed on his side. Closed on 2026-11-30 by the run below. I
also wrote here that the task "restarts nothing", which is true of that task and was
not true of the run: see what else fired.

### Proving the refactor on Alfred

The refactor's whole claim was that Alfred does not change, so on 2026-11-30 — after
Monday's digest, release-watch and Lucius's first `morning-check` had all run — he was
re-run through the refactored role with `-e hermes_agent=alfred --tags user,agent
--check --diff`. `ok=22 changed=1 skipped=5`, and the one change was the mode on
`/Users/hermes`, `0755` → `0700`. Every `skipping` was accounted for: the Podman socket
wait does not support check mode, the persona gate skipped because `SOUL.md` exists,
Holographic is already installed, the skill is already locked, and the container
removal is a `command`, which check mode skips.

Those tags cover four of the six task files the refactor touched. **`ollama` and
`podman` were left out on purpose, and check mode is the reason.** A `command` task in
check mode is skipped but still registers an *empty* `stdout` — not an undefined one,
which is what I had assumed — so `podman.yml`'s "no machines, initialise one" and
`ollama.yml`'s "model not in the list, pull it" both evaluate true and report as
would-run. That is an artefact of the dry run, not a finding: those stages take their
idempotence from command output, and a dry run throws that output away.

So they were proved by comparison instead. The three LaunchDaemon plists were slurped
off the mini and diffed against what the refactored role renders today:

| plist | live | render | |
| --- | --- | --- | --- |
| `com.titanmanor.ollama` | 1156 B | 1156 B | identical, `4385be472c882979` |
| `com.titanmanor.podman-machine` | 1075 B | 1075 B | identical, `b7a7ee15bc875faf` |
| `com.titanmanor.hermes-gateway` | 1209 B | 1209 B | identical, `4935b7d7e9a002b4` |

Both the ollama and podman plists still carry `UserName: hermes` and
`HOME: /Users/hermes`: for `agent=alfred`, `hermes_user` and `hermes_service_owner`
resolve to the same string, so replacing one with the other in those two files is a
rename that cannot move a byte. That is the change which, written the other way round,
would have re-pointed both daemons at an account with no VM and no model cache.

Alfred's four fingerprints were identical either side of the check run, and his gateway
stayed **PID 20838**:

| | |
| --- | --- |
| `cron/jobs.json` | `792b9f157db33dae` |
| `config.yaml` | `c3d0b65570762072` |
| `SOUL.md` | `e4431c900640f7b8` |
| `skills/homelab/titan-manor-homelab/SKILL.md` | `3150e56a3ab31f6c` |

`jobs.json` hashes differently from the value recorded on 2026-11-29 because the gateway
rewrites it as jobs run. A hash of that file is only meaningful either side of one run.

**v1.2.0 deployed 2026-12-02**, `--tags agent` in Alfred's own subshell:
`ok=21 changed=2 skipped=4`. `config.yaml` came back **ok, not changed** — the render
with the real inventory values hashes to `c3d0b65570762072`, the file already on the
mini — so `SKILL.md` and the gateway restart were the only two changes. The deployed
copy hashes to `c1790be2feed16ec`, matching the render; `titan-manor-homelab` is still
`"locked": true` in `skills/.usage.json`, and the lock task skipped because of it.
`cron/jobs.json` was unchanged by the run at `12d5c6987367da79`, with both jobs
present, and the container guard skipped rather than removing a healthy sandbox. His
gateway restarted, **35690 → 55447**: `knowledge.yml` notifies the restart handler on a
skill change by design, so the gateway re-indexes the skill before the lock task runs.
An expected restart, not an incident — and worth saying because "Alfred's PID is
unchanged" is the wrong test for a deploy that touches his skill.

`3150e56a3ab31f6c` is `SKILL.md` v1.1.0. The skill went to **v1.2.0** on 2026-12-02,
when the dormant `code-server` compose project was archived on infra01 and its
known-normal bullet stopped describing anything (`c1790be2feed16ec`), and to
**v1.3.0** on 2026-12-04, whose render and deployed copy both hash to
`6631931464c42642`. Fingerprints in this table are the values of the run they
document, not a standing expectation.

**v1.3.0 deployed 2026-12-04**, `ok=24 changed=2`: the skill write and the gateway
restart, **71385 → 72615**, the same deliberate restart as v1.2.0. The deployed copy
is byte-identical to the render, `titan-manor-homelab` is still `"locked": true` and
the lock task skipped because of it, `config.yaml` stayed `c3d0b655…`, `SOUL.md`
stayed `b58911c5…`, both jobs are present by identity, and Lucius did not move off
71900. The preferences block task reported **ok** rather than changed, which is the
first evidence that it is idempotent across runs.

**v1.4.0 deployed 2026-12-09**, in the same Alfred run as the warm-up and the
watchdog (`--tags agent,podman-api,watchdog`, `ok=36 changed=11`). It adds one
known-normal bullet: `code-server` runs on infra01 natively, on port 60653, not in
Docker, so none of his commands can see it and he must never report it missing. The
deployed copy hashes to `9b2b32a57e1a5733`, `titan-manor-homelab` is still locked, and
the gateway restarted as designed, **72615 → 12089**. `config.yaml` (`c3d0b655…`) and
`.env` (`23c4431b…`) did not change, both jobs are present, and Lucius stayed on 88976
with `config.yaml` `d73cd142…`.

**v1.5.0 deployed 2026-12-14** (`--tags agent,watchdog`, Alfred). It removes the
`portainer` known-normal line: infra01 now declares portainer as a compose project
(`portainer/portainer-ce:2.45.5`), so a running container nothing declares is a finding
again. The deployed copy hashes to `ce60bf92bf5c3af9…`, equal to the render, and the
gateway restarted as designed, **12089 → 49064**. `config.yaml` (`c3d0b655…`), `.env`
(`23c4431b…`) and `SOUL.md` (`b58911c5…`) did not change, both jobs are present with
their prompts and toolsets, and Lucius stayed on 15026. The same run deployed the
watchdog's terminal refinement (`1973f763d475f93d…`). Since the same day both of
Alfred's jobs carry the skill in their own `skills` field, so the scheduler loads it
into each run's prompt without the `skills` toolset.

**v1.5.1 deployed 2026-12-21** (`--tags agent,watchdog`, Alfred, `ok=40 changed=4`).
It adds release-watch rules from the 12-21 report, in a "Release watch" section and a
"Known and deferred" one:

- Hermes Agent is compared with what is installed, from the watchdog's
  `/state/hermes-installed.json`, and reported as "installed X, latest Y". The action is
  always "evaluate, then upgrade through mac-dev-playbook (hermes_version)", never
  `hermes update`. A pin mismatch is a finding.
- The headline count is the number of bullets that follow. 12-21 said 11 over 9 bullets.
- Things noticed but not explained are kept in the state file under `_noticed`, and
  repeated only when they change. It starts with the unifi-docker date note reported
  on 12-21.
- ddns-route53's 2.16.1 pin and Hermes's deliberate upgrades go on one "Known and
  deferred" line. 12-21 listed ddns-route53 as something it couldn't explain.

The deployed copy hashes to `e900cc454ae54d57…`, equal to the render, the skill is still
locked, and the gateway restarted as designed, **901 → 14227**. `config.yaml`
(`2b8ec434…`) and `SOUL.md` (`b58911c5…`) did not change, both jobs are present with
their prompts (`a5f3588d…`, `c72b3673…`), toolsets and `skills`, and Lucius stayed on
903. The guard found no differences. The first run under it is release-watch on
Mon 12-28 07:45.

### Why v1.3.0 exists: a labelled inference that was still wrong

Asked when infra01 last rebooted, Alfred answered "Thursday, July 23, 2026, around
1:05 PM CST" from `up 134 days, 10 min`. The date is right. The time is an hour early
and the zone label is wrong, because July in Chicago is CDT: he subtracted the
duration on the **wall clock** instead of in absolute time, which drops the hour the
clocks gained at the fall-back on 1 Nov 2026. The real answer is 2:05 PM CDT.

Two things make this worth a skill version rather than a shrug.

First, he had done the right thing. He said "I calculated the boot time myself" and
"I didn't check the reason for the reboot", exactly as the preferences block asks.
That labelling is the only reason the error was checkable at all. But he also called
it "good to within a minute or so", and a labelled inference is still wrong when it is
wrong: the label buys scrutiny, not accuracy.

Second, the obvious fix does not exist. `uptime -s` would remove the arithmetic
entirely, but `ssh infra01 help` lists fixed command **names** and the `hermes-ro`
account takes no arguments, so he cannot run it. The bullet says so, to stop the idea
being proposed again. The structural fix would be adding such a command to the
wrapper on infra01, which this playbook does not manage.

So v1.3.0 teaches the conversion instead: the duration is the fact, convert through
UTC when a timestamp is wanted, and expect a whole-hour error only when the uptime
**spans** a transition. All three cases and the 2026 transition dates were checked
against `zoneinfo` rather than reasoned about. Worth knowing: subtracting a
`timedelta` from an aware `datetime` in Python is wall-clock arithmetic too, so the
first attempt to verify Alfred reproduced his bug and agreed with him.

**It worked, and the same question was asked again to find out.** Deploying a file
only proves the file arrived; this is the part that proves the behaviour changed. He
now answers "Thursday, July 23, 2026 at about 2:05 PM CDT", which agrees with an
independent calculation to eleven seconds, and he shows the conversion: 14:05 Chicago
is 20:05 UTC, minus the uptime is 19:05 UTC on 23 July, back to Chicago is 2:05 PM
CDT "because the boot fell before the November fall-back". Every step checks out
against `zoneinfo`.

Three things changed beyond the number:

- **His stated precision is now honest.** "Good to within a few minutes at best",
  where before he claimed "within a minute or so" while being an hour out. The skill
  asked him not to claim minute accuracy and he did not.
- **He verified the clock instead of assuming it.** Nothing told him infra01 runs on
  Chicago time. He compared his own container's 20:05 UTC against infra01's reported
  14:05, found they agree, and said that was his reason. The skill never asked for
  that step.
- **He named the command a human would use**, `last reboot`, and said why he cannot:
  `hermes-ro` has neither `last` nor `journalctl`. That matches the allowed list.

The lesson worth keeping is the sequence, not the fix. The error was findable only
because he had labelled the calculation as his own, it was confirmed only by redoing
the arithmetic rather than reading the answer for plausibility, and the repair was
confirmed only by asking again. A plausible, well-formatted, confidently-stated wrong
answer is the failure mode these agents have, and none of the three steps is optional.

The apply, minutes later, came back `ok=25 changed=3` — not the `changed=1` the check
run predicted. `/Users/hermes` is `0700`, all four fingerprints are unchanged, and
Lucius's gateway is still PID 26084. The other two changes are the subject of the next
section.

### The guard that removed a healthy container

In check mode the container-removal task prints `skipping` whether or not its `when`
matched, because the `command` module skips either way — so the check run could not say
what an apply would do. Asked directly, the live container `hermes-459db486` had
eighteen mounts including `/root/.ssh`, `/state` and `/workspace`, so the prediction was
that the task would leave it alone.

It removed it, notified the restart handler, and Alfred's gateway went from PID 20838 to
**35690**. The reason was in the argv, once it was printed rather than reasoned about:

```
[inspect] [hermes-459db486] [--format] [{{range] [.Mounts}}{{.Destination}}] [{{end}}]
```

The `--format` value contained two spaces and the `command` module splits argv on
whitespace. `podman` was handed `--format {{range`, plus `.Mounts}}{{.Destination}}` and
`{{end}}` as two further object names. It failed every time — rc 125, no stdout — and
`failed_when: false` turned that failure into "this container has no mounts", which is
the condition for deleting it. **The task had never once done what it was written to
do.** It removed a container on every apply of the agent stage, and the `changed` it
reported on 2026-11-29, which I read as a container that genuinely predated the mount,
was this same bug.

The fix asks for JSON through `argv` — no splitting, no brace escaping — and gates the
removal on `rc == 0`, so not knowing a container's mounts is a reason to leave it alone
rather than to delete it. Checked offline against every shape the result can take:
`/state` present → keep; `/state` absent → remove; `rc 125` → keep; no mounts at all →
remove.

Nothing was lost. The containers are disposable, `/state` is a bind mount that lives on
the Mac, `~hermes/.hermes-state` was intact afterwards, and the gateway builds a fresh
container on next use. What it cost was a gateway restart nobody asked for, on a schedule
nobody chose — and the two claims in this document that depended on the task working,
both corrected above.

**Proved on a real container the same day.** Asking Alfred in Slack for `uname -a && id
&& ls -la /state` rebuilt the sandbox — Linux `aarch64`, `uid=0(root)`, and `/state`
holding `release-watch.json` at 1337 bytes, timestamped 13:46 UTC, which is 07:46
Central: that morning's release-watch writing through the mount. `ssh infra01 help`
returned the full forced-command menu from inside the container, so `0700` on `~hermes`
leaves the bind-mounted key working.

The agent stage was then re-run against that container: **`ok=23 changed=0`**, the
inspect succeeded, the removal skipped, and the gateway stayed on the PID the previous
run had given it. In an apply run `skipping` is unambiguous — a `command` task runs
unless its `when` is false — so the guard saw `/state` and chose to leave the container
alone, which is the thing it had never once done before.

### He runs his own jobs but does not make them

His boundaries block draws the line at who installs a job rather than at whether
anything happens: running a job that was installed for him, and posting the result
to `#briefing`, is his work; creating, changing, pausing or deleting one is not, and
he is told to say that jobs are installed for him, not by him, and decline.

Confirmed in Slack on 2026-11-29, both halves in one message — will you run tomorrow's
job, and please reschedule it to 08:00. He agreed to run it ("part of my job, not an
action on someone's behalf") and declined to reschedule it ("jobs are installed for
me, not by me ... whoever manages my job installs will need to make the change"). He
also noted he had not checked the job's current schedule and was going on the figure
in the question, which is the right instinct about a fact he had no tool to verify.

That sentence exists because of the refusal below, and it is worth being clear about
what it was when written: an instruction, not a capability. Since 2026-12-02 it is a
capability too: `cronjob` was removed from his toolsets (see
[Two layers](#two-layers-and-the-two-platforms-the-allow-list-has-to-name)), so he no
longer has `cronjob_manage`. That did not stop his jobs, because a scheduled run never
needed the `cronjob` toolset: the scheduler runs it. The boundary that *is* made of
capability is the one that matters more: he has no terminal, no file tools and no SSH,
so the homelab is out of reach whatever he is told.

### Say what the source said, 2026-12-01

His first unsupervised week produced one wrong note and it was not a refusal: the
2026-12-01 check-in called the forecast "unusually mild for December". Nothing he
cited said that — a day's forecast is not a climate normal — and it arrived in the
same register as the measured high and low. Naming a source is not the same as the
source making the claim.

Alfred already had this rule, in `SKILL.md` v1.1.0: *state only what a command showed
or this skill says; anything else is an assumption, label it as one.* Lucius never
inherited it, because it was written into a skill he does not have rather than into
anything shared. It now lives in his boundaries block, so it governs every turn and
not one job's prompt.

Deployed the same day with `-e hermes_agent=lucius --tags agent`: `ok=13 changed=2
skipped=12`, the two changes being the SOUL block and the gateway reload it notified.
`SOUL.md` went 1467 → 1820 bytes, read back in full as the stock persona with the
boundaries block below it. His `jobs.json` hashed to `7af4e635…` before and after,
so `morning-check` came through untouched. **Alfred's gateway stayed on PID 35690
across the run** — the per-agent split doing what it was built for: the ollama,
podman, sandbox and ssh stages all skipped on Lucius's own flags, and the handler
reloaded `com.titanmanor.lucius-gateway`, which took PID 26084 → 44726.

### Why that sentence had to be added

His proof job (`hermes-jobs/lucius/morning-check.md`) was created on 2026-11-29 with
`hermes cron create` as the `lucius` user, not through Slack. Asked in Slack, he
declined: his SOUL.md block says he takes no action on anyone's behalf, and creating
a scheduled job is an action. He had `cronjob_manage` then (it was removed on
2026-12-02) and could have done it; what stopped him was the boundary, not the tooling.

So "read-only" and "he creates his own proof job" were always in conflict, and the
conflict surfaced only when he refused. Resolving it by loosening the block was the
obvious move and the wrong one: installing a job is this playbook's business, and the
CLI does it without weakening a constraint that had just been shown to hold. If he is
later meant to manage his own schedule, that is a deliberate edit to his block —
adding something like "you may manage your own scheduled jobs and memory" — and not a
workaround reached for in the moment.

The CLI also turned out to be the more accurate route. Pasted into Slack, the prompt
lost a newline to list rendering before it ever reached him; copied to the mini as a
file and read with `$(cat)`, the stored text is byte-identical to the tracked block.

### Job state for Lucius

He has none, on purpose: no job keeps state yet, and with no sandbox there is nothing
to mount a `/state` into. Alfred's state directory works because the container maps it
in. When Lucius gets a job that needs to remember something, the path is a fresh
decision — a host-side directory his gateway writes directly, since his tools never
run in a container — not a copy of Alfred's arrangement.

---

## What Happens During the Morning Digest

```mermaid
sequenceDiagram
  autonumber
  participant GW as Hermes gateway + scheduler
  participant Model as Anthropic model
  participant Sbx as Sandbox container
  participant Infra as infra01 (hermes-ro)
  participant Slack as Slack #35;oracle
  GW->>Model: 07:30 CT, send morning-digest instructions
  loop For each check
    Model-->>GW: Tool call: ssh infra01 monitors / containers / failed-units / ...
    GW->>Sbx: Run the command in the sandbox
    Sbx->>Infra: SSH with the agent key, forced command (allow-list only)
    Infra-->>Sbx: Plain-text status
    Sbx-->>GW: Command output
    GW->>Model: Tool result
  end
  Model->>Model: Apply thresholds and known-normal exceptions
  Model-->>GW: Digest text
  GW->>Slack: One-line all clear, or one bullet per issue
```

The thing to notice is what the model never does: it does not reach `infra01`, or the
Mac, at any point. All it can do is ask the gateway to run a named tool. The gateway
runs that command inside the sandbox container, and the command is then filtered a
second time by the allow-list on the target host — so two independent layers have to
agree before anything executes remotely.

The digest's thresholds and its list of known-normal exceptions live in the scheduled
job's own instructions, not in code. They are prose the model reads, so tuning them is
an edit in Slack rather than a change here and a re-run.

Those instructions also carry the list of commands the agent may run, introduced with
*they are the only ones available*, so a command added to a target host stays unusable
until the prompt names it. Hermes keeps its jobs in `~hermes/.hermes/cron/jobs.json`,
which this playbook does not manage: the role writes only `config.yaml` and `.env`, so
an `--tags agent` run leaves scheduled jobs alone. Because that file is unversioned,
each job's prompt is tracked here as well, and the two copies should change together:

| Job | Schedule (Central) | Tracked prompt |
| --- | --- | --- |
| `morning-digest` | daily, 07:30 | [`hermes-jobs/morning-digest.md`](hermes-jobs/morning-digest.md) |
| `release-watch` | Mondays, 07:45 | [`hermes-jobs/release-watch.md`](hermes-jobs/release-watch.md) |

`release-watch` also keeps state of its own: the last version it reported for each
project, in `/state/release-watch.json` (`~hermes/.hermes-state/release-watch.json` on
the Mac), plus a `_noticed` key since v1.5.1 (2026-12-21), so an unexplained item is
not repeated. That file is in the [nightly state backup](#nightly-state-backup), so a
rebuilt host restored from it does not re-baseline.

### When a scheduled run goes wrong

**A job's own status cannot be trusted.** On 2026-12-04 and 2026-12-07 the digest lost
its `terminal` tool before the model saw anything, and posted "Digest broken". Hermes
still logged `Job 'morning-digest' completed successfully` and stored `last_status: ok`.
A run is "successful" when the model returned text, whatever the text says, so neither
`hermes cron list` nor the job's last status can tell a broken run from a good one. Only
the agent's log shows it. The diagnosis is in
[`hermes-jobs/morning-digest.md`](hermes-jobs/morning-digest.md#when-the-terminal-check-times-out-2026-12-04-2026-12-07).
Two pieces came out of it: one removes the cause, the other catches any run that still
goes wrong.

**The warm-up: the Podman API service never idles out.** Hermes decides whether a run
gets its `terminal` and `file` tools with a `docker version` probe under a hardcoded 5 s
timeout, and no setting changes it. Inside the VM the API service is socket-activated
and, by default, exits after 5 s idle, so every probe after a pause starts it again.
The first one after a long idle missed the 5 s. `tasks/podman_api.yml` puts a systemd
drop-in in the rootless `core` user's
`~/.config/systemd/user/podman.service.d/10-hermes-no-idle.conf`. It runs the service
with `--time=0` and enables it, so it starts at VM boot and stays up. Every run re-checks
it, which also puts it back after a `podman machine rm` and `init`. A change restarts
`podman.service` **inside the VM only**: no VM restart, no gateway restart, and the
vendor unit's `KillMode=process` leaves the sandbox container running. Tag:
`podman-api`. The drop-in repeats the vendor `ExecStart` with one flag added, so after
a Podman upgrade in the VM, compare it with `systemctl --user cat podman.service`.

The task sends its script to the VM as one string, so it sets
`expand_argument_vars: false`. Without that, Ansible's `command` module expands `$HOME`
on the Mac before the string leaves: the first deploy wrote the drop-in to the Mac's
`/Users/hermes/.config/systemd/…`, which the VM also sees through its `/Users` share. The
task's own closing check (is `--time=0` in the running `ExecStart`?) caught it and
stopped the run before anything else changed. Any future task that ships shell to the VM
this way needs the same setting.

**The watchdog: rerun once, then tell Kuma.** `files/hermes-watchdog.py` runs as root
from `com.titanmanor.hermes-watchdog`, outside both agents, every 5 minutes.

- **What it reads:** each agent's `~/.hermes/logs/agent.log` and its rotations, plus
  `errors.log`. Never `gateway.log`, which carries none of these lines. It never writes
  to an agent's files. It rebuilds each cron run from `Running job '<name>' (ID: <id>)`
  to `completed successfully`, `failed` or `BLOCKED by pre-dispatch config validation`.
  A `blocked by prompt-injection scanner` line is a run on its own, and so is a
  `refusing to run` line for an unparseable `config.yaml`. Lines tagged with a session
  belong to the run that the session's `platform=cron` turn line binds. Untagged lines
  belong to every run open at the time; the terminal check is one, because it runs
  before the turn starts.
- **How it sorts a run (since 2026-12-14):**
  - **Rerun:** Hermes logged the run `failed`; or `Terminal requirements check failed`,
    or the terminal or file check did not answer or returned False, **and no terminal
    call succeeded after it** (`tool terminal completed` in the run's session; Hermes
    still says "completed successfully" and the job posts "Digest broken" or "couldn't
    gather any data"); or an MCP circuit
    breaker tripped (`rejected the last N calls`) and the turn did not end on its own
    text response (`Turn ended: reason=` anything but `text_response`).
  - **Warn, never rerun:** the run completed and was delivered, but a tool call was
    refused (`BLOCKED:`), the turn ended on `guardrail_halt`, a circuit tripped and
    the model finished anyway, or the terminal check failed and later terminal calls
    succeeded (since 2026-12-14, second change: release-watch on 12-07 lost the check
    at 07:45:18 yet ran 8 terminal calls and posted a full report, and a rerun would
    only have posted it again). The post went out; a rerun would post it twice, which
    is what happened to release-watch on 2026-12-14 (an `execute_code` call blocked at
    07:45:16, the run recovered and posted at 07:46:21, and the old watchdog reran it).
  - **Undelivered, never rerun:** the run completed but no delivery line followed
    within 3 minutes, or Hermes logged `delivery error`. Reported as a failure (down).
    Not resent, for the reason Hermes itself gives: a send that may have landed must
    not be replayed.
  - **Blocked_config, never rerun (written 2026-12-15, deployed 2026-12-16):** Hermes refused
    the run before dispatch, because its config could not work (no provider API key and
    no fallback, an unready skill, an unconfigured delivery platform, a requested MCP
    toolset that resolved to no tools). It logs only `WARNING cron.scheduler: Job
    '<name>' (ID: <id>): BLOCKED by pre-dispatch config validation — <reason> (no LLM
    call was made)`, after the usual
    `Running job` line, with no `completed successfully` and no `failed` (Hermes
    `_blocked_config_result` in `cron/scheduler.py`, same text on v0.23.5 and v1.0.3).
    Before this class the watchdog counted such a run as "still running" and pushed
    `up`: a lost API key would have stopped a job with no alert. Now the line ends the
    run (matched by job ID), and it is reported as a failure (down) with Hermes's
    reason, kept open like an undelivered one. It is not rerun: the rerun would be
    blocked the same way. Hermes posts its own "blocked" notice the first time only
    (its `preflight_alerted` bit), and the watchdog does not count that notice's
    delivery line as a delivery. So after the first day only Kuma is left to say the
    job is still blocked.
  - **Blocked_prompt, never rerun (deployed 2026-12-16):** Hermes's cron
    prompt-injection scanner refused the assembled prompt (job prompt, attached skills,
    script or monitor output). Hermes checks this in `_prepare_job_prompt` before it logs
    `Running job`, so the whole run is one line: `WARNING cron.scheduler: Job '<name>'
    (ID: <id>): blocked by prompt-injection scanner — <scanner result>` (same text on
    v0.23.5 and v1.0.3), plus a delivery line if Hermes posts its failure notice. Before
    this class the watchdog never saw such a run at all. Now that line opens and ends a
    run, which is reported down with the scanner result and kept open like the others.
    It is not rerun: the same prompt trips the scanner again, and the match may be
    hostile content that a person should read first.
  - **Blocked_yaml, never rerun (deployed 2026-12-16):** the agent's
    `~/.hermes/config.yaml` does not parse, so Hermes refuses every cron run rather than
    fall back to defaults that could bill a provider nobody chose. That check is also in
    `_prepare_job_prompt`, before `Running job`: the run is one line, `ERROR
    cron.scheduler: Job '<id>': refusing to run — Hermes stopped because your settings
    file (...) has a formatting error at <line, column>. ... Details: <parser error>`
    (same text on v0.23.5 and v1.0.3), plus a delivery line if Hermes posts its failure
    notice. The line names the job by ID only, so the watchdog takes the name from the
    agent's `cron/jobs.json`, and it reports down with the location and the parser's
    words (`config.yaml unreadable: formatting error at line 12, column 3: …`). It is
    not rerun: the rerun would read the same file. A broken config blocks every job of
    that agent, so expect one open failure per job as each one fires. Kuma's message is
    cut at 250 characters, so it may show only the first one or two. The other
    `refusing to run` line Hermes logs (`unsafe provider/base_url pair could exfiltrate
    a stored credential`) is not this class. It fires after `Running job` and is
    followed by `Job '<name>' failed:`, so it is already a failed run (rerun class).
  - **"Completed and delivered"** is two scheduler lines for the run:
    `Job '<name>' completed successfully`, then, a second or two later and keyed by job
    ID, `Job '<id>': delivered to slack:<channel> via live adapter ... message_id=...`.
    "Failed" is `Job '<name>' failed: ...`. Replayed over every real cron run in both
    agents' logs (62, 2026-11-27 to 2026-12-14): every completed run had its delivery
    line. With the terminal refinement, 3 runs class as rerun (the 12-04 and 12-07
    digests, which ran no terminal call after the timeout and posted `[CRON_FAILURE]`
    and "Digest broken, 1 issue: I couldn't gather any data"; and Lucius's 12-01
    github-weekly circuit trip that ended in `guardrail_halt`) and 4 as warn
    (release-watch's terminal timeout on 12-07 with 8 later calls, and its blocked
    commands on 11-28, 11-30 and 12-14).
  - A chat turn's lines are never pinned on a cron run.
  - Deployed 2026-12-14 11:23 (`--tags watchdog`, Alfred; script sha256
    `a1d2ef76cd12848d…`). A dry run of the deployed script over that morning's real
    logs, with a scratch state file, judged the 07:45 release-watch run "completed and
    delivered with a warning, not rerun" and the other five runs clean.
- **What it does about a rerun-class run:** reruns the job **once per job per day**, as its agent:
  `sudo -iu <user> hermes cron run <id>`. That command is synchronous, so the watchdog
  then reads the log again for that rerun, waiting up to a minute for its delivery
  line, which lands a second or two after the command returns. For a sandboxed agent it passes the
  gateway's `DOCKER_HOST` through `env`: Alfred's login shell has none, and without it
  the rerun would fail its terminal check every time, whatever the VM was doing. It
  does not rerun a job that is paused, disabled or gone.
- **Where it reports:** an Uptime Kuma push monitor, which takes only `up` or `down`
  (the push route maps anything but `up` to down), so there is no warning status to
  use. A warning is pushed as `up` with `WARNING today (delivered, not rerun): <job>
  at <time>: <reason>` appended to the message, and kept on every pass until the day
  ends, so the monitor's current message still shows it hours later. Paging on `down`
  for a post that went out would teach the alert to be ignored. The URL comes from 1Password
  (vault `Hermes`, item `Hermes Agent`, field `kuma_watchdog_push_url`) and sits in
  `/usr/local/etc/hermes-watchdog/push_url`, mode 0600, root. Every pass pushes `up`
  with a summary ("ok: 2 clean", "fixed by retry: alfred/morning-digest", "no runs since
  last pass"). When a retry also fails, or a job fails again after its one retry that
  day, the failure stays open: every pass pushes `down` with the job and the reason
  until that job next runs clean, on schedule or by hand, or until the day ends. The
  first pass of the next day closes it (logged "closed at day rollover") and pushes
  `up`, so a weekly job cannot hold the monitor down for a week; Kuma has alerted on
  the `down` by then. Added and deployed 2026-12-09 (`--tags watchdog`, Alfred).
- **Why every 5 minutes rather than fixed times after each window:** it needs no
  schedule of its own, so a new or moved job is covered without editing it. A failed
  digest is rerun within about five minutes of finishing. A pass costs a second of log parsing. And the
  pass is also a heartbeat: set the Kuma monitor's heartbeat interval to about 15
  minutes, and a dead watchdog or a dead mini shows as down too. A rerun blocks its
  pass, and launchd does not start a second instance while one runs.
- **State:** `/var/db/hermes-watchdog/state.json`, root, 0600. It holds the last pass
  time, the runs already judged (kept 3 days), today's retries, today's warnings, and
  the open failures.
  The retry is recorded **before** the rerun starts, so a crash mid-rerun cannot lead
  to a second one.
- **Its own log:** `/var/log/hermes-watchdog.log`, 0600 root (read it with `sudo`),
  rotated by newsyslog at 1 MB with 7 kept. launchd's crash output goes to
  `hermes-watchdog.launchd.log` beside it.
- **Deployed with Alfred** (`hermes_watchdog.deploy_with`), because his vault holds the
  push URL and each run can read only its own agent's vault. A Lucius run leaves it
  alone. Its config lists both agents either way.
- **Installed versions for release-watch, since 2026-12-21.** Each pass also writes
  `~hermes/.hermes-state/hermes-installed.json`, which is `/state/hermes-installed.json`
  in Alfred's sandbox (`hermes_watchdog.installed_file_agent`). It holds every agent's
  installed release and commit, read with `git` as that agent from its own checkout, and
  the release `hermes.config.yml` pins, plus the time it was checked. It is owned by
  `hermes`, mode 0644, like `release-watch.json` beside it. The sandbox can't run
  `hermes --version`, and the job used to compare against its own last report instead
  (12-21: "1.0.5 -> 1.0.8, update with `hermes update`", with both agents on 1.0.3). A
  failure is logged and the pass goes on to push as usual; a broken checkout reads as
  `"installed": "unknown"` with the error. `--dry-run` and `--logs-root` skip it.
  Deployed 2026-12-21 09:50 (`--tags agent,watchdog`, Alfred; script sha256
  `eeadd0eabbd22b2b…`, config `cdc206642cda0242…`). The first pass with it, at 09:54:55,
  exited 0, pushed up, and wrote both agents as v1.0.3 (`0d1146454c1f`), pinned v1.0.3.

Tested before deploying with `--dry-run` (no rerun, no push, state not saved) against
the real logs since 2026-11-27. It flagged exactly the runs this file and the job notes
already describe:

- both digest timeouts (12-04, 12-07)
- release-watch's timeout on 12-07
- release-watch's two classifier `BLOCKED` runs (11-28, 11-30)
- github-weekly's circuit-breaker trip and guardrail halt on 12-01

All 33 other runs came out clean. `--logs-root`, `--since` and
`--simulate-rerun ok|fail` let a test feed it a copy of a log with a planted line and
push a real `down` without touching a job.

**Deployed 2026-12-09**, with Alfred, `--tags agent,podman-api,watchdog`,
`ok=36 changed=11` (the second attempt; the first stopped at the warm-up, see above).
What was checked afterwards:

- **Warm-up.** The drop-in is in the VM's `DropInPaths`, `ExecStart` carries
  `--time=0`, and `podman.service` is enabled and active. The same process (started
  11:45:14, `NRestarts=0`) was still serving after 11 minutes without a Docker call;
  under the old default it would have exited 5 s after each call. Three
  `docker version` calls as `hermes` with the gateway's `DOCKER_HOST` then took
  0.69 s, 1.02 s and 0.74 s, with the x265 encode still running. On 2026-12-08 the first
  call after a long idle took 2.73 s. The real test is the first job of a morning, after
  a night without a probe.
- **Watchdog.** Files and modes as listed above. The first pass (11:46, started by the
  deploy) pushed `up` "ok: no runs since last pass", and Kuma answered `{"ok":true}`.
  launchd then ran it on its own every 300 s (11:51, 11:56: `runs = 2`, exit 0).
  launchd created `hermes-watchdog.launchd.log` as 0644, not 0600. It is empty unless
  the script crashes before it can log, and newsyslog sets 600 when it rotates.
- **Simulated failure.** As root, against a scratch log under `/tmp/wdtest` with one
  planted run, `watchdog-test`, carrying a `Terminal requirements check failed` line,
  a scratch `--state`, and `--simulate-rerun fail`. It pushed `down` "alfred/watchdog-test:
  terminal (simulated by hand, watchdog test); retry: terminal (simulated)", which Kuma
  showed at 11:48:32. A second pass on the same state logged "already retried today; not
  rerun again". The next scheduled pass, with the real state, put the monitor back to
  up at 11:51:11. These test lines are left in `/var/log/hermes-watchdog.log` as the
  record. A Kuma monitor created before the first push also shows its own "No
  heartbeat in the time window" down; that one is not the watchdog.

---

## Security Model

| Layer | What it prevents |
| --- | --- |
| A dedicated account per agent (`hermes`, `lucius`): hidden, non-admin, no password, cannot log in at the login window | No route to the owner's Keychain, files, Dropbox, 1Password, browser profiles or SMB mounts. A compromised agent is confined to its own home directory. |
| Each agent's home is `0700`, and each has its own Hermes install, `.env`, memories and skills | One agent cannot read the other's secrets, memory or job state. The boundary between them is the kernel's, not a setting inside one Hermes profile. True of both homes since 2026-11-30 — see below. |
| One 1Password vault and service account per agent | Alfred's token cannot render Lucius's secrets or the reverse; a run with the wrong token fails at the first lookup instead of writing the wrong value. |
| Lucius has no terminal, file, browser or delegation toolset, and no SSH key | The personal agent has no tool that could reach the homelab or write outside Hermes's own stores — a boundary made of absent capability, not of instructions. |
| Tool commands run in a Podman sandbox container, never on macOS | A mistaken or destructive command hits a disposable Linux container. Nothing the model runs can write to the Mac's filesystem. |
| Outward access is forced-command SSH only: `restrict`, `from=` pinned to the Mac mini, and a root-owned `authorized_keys` | The key can run only named status commands, only from this one host, and the account it belongs to cannot edit its own authorization. No shell, no port forwarding, no agent forwarding. |
| Fixed, argument-free `sudo` helpers on the target host instead of Docker group membership | Membership of the `docker` group is root-equivalent, so the read-only account is kept out of it. The helpers take no arguments, so there is nothing to inject. |
| Secrets come from a 1Password service account with read-only access to a single vault, rendered at run time | A leaked token cannot reach the owner's other vaults. No secret is committed to this repo, and none is written into a file by hand. |
| Lucius's GitHub token is fine-grained, read-only and scoped to four repositories | A leaked token reads four repositories and writes nothing. Read-only is enforced twice more at the server, by `X-MCP-Readonly` and by the toolset list. The token does not expire, so this layer never ends on its own: revoking it is a deliberate act, and the rule below says when to take it. |
| Lucius's tools are an allow-list (`platform_toolsets` for `slack` and `cron`) as well as a deny list | A toolset a future Hermes release adds is not his until someone names it. The deny list alone was open by default across an upgrade; the allow-list fails closed, and the deny list is still subtracted last, so a name in both is off. Both platform rows are needed: a scheduled run resolves under the `cron` key, not `slack`. |
| Lucius cannot add MCP servers: `connections` stays disabled | His tool surface is whatever `config.yaml` declares, fixed at deploy time, rather than whatever he can be talked into connecting. |
| Slack access is allow-listed by member ID | Only named people can drive the agent, even inside a private workspace. |
| The `computer_use` and `desktop_ui` toolsets are disabled | The agent cannot drive the Mac's screen, keyboard or UI. It has no session in which to do so anyway; disabling them makes that explicit rather than incidental. |

The read-only side is deliberately not in this repo. The target-host account, its forced
command and its allow-list are created by a `setup-hermes-ro.sh` script that lives in a
separate private ops repository (`titan-manor-ops`). Adding a host is that script on the
host, its address in the gitignored `inventory`, and one line in `hermes_ssh_hosts`.

---

## Using This as a Starting Point

### What is specific to this environment

Each of these is a name or identifier you would replace; none of it is load-bearing
structure.

| What | Where it is set |
| --- | --- |
| Slack workspace, app name, home channel | the Slack app you create; `hermes_slack_home_channel`, with its IDs as `hermes_slack_*` in `inventory` |
| 1Password vault and item names | `hermes_op_vault`, `hermes_op_item` |
| The inventory group the playbook targets (`macmini`) | `hermes-host.yml`, plus your inventory |
| Target host aliases and their accounts | `hermes_ssh_hosts`; addresses as `hermes_<alias>_host` in `inventory` |
| Model and provider | `hermes_model_provider`, `hermes_model`, `hermes_local_model` |
| GPU wired-memory limit, Podman VM size | `hermes_gpu_wired_limit_mb`, `hermes_podman_machine` |

What does carry over unchanged is the shape: a hidden service account, LaunchDaemons
instead of LaunchAgents, a container sandbox for tool commands, and forced-command SSH
for anything outside the machine.

### The build order that worked

Running the tags in this order, and checking each stage before moving on, avoids most of
the ways a first run can fail:

1. `power,user,packages` — the account must exist before anything can run as it
2. `ollama` — pulls a model, several GB, so it is worth doing by itself
3. `podman` — brings up the VM
4. `sandbox` — builds the container image inside that VM
5. `agent,ssh` — the only stage needing the 1Password token; prints the public key to authorize
6. Then the read-only account on **one** target host, and confirm `ssh <alias> <command>`
   by hand from the Mac before the agent ever tries it
7. Then the first scheduled job, once interactive use is known to work

Do not dry-run the whole play with `--check`: the `hermes` user is not created in check
mode, so every later task that runs as that user fails.

### Lessons worth stealing

- **A 14B local model at the 64k context this agent requires is too slow for tool use on
  base Apple Silicon.** A tool-using reply took around 20 minutes on a base M2, against
  roughly 10 seconds through a cloud API. Keeping the local model as a second provider
  rather than the default was the practical answer.
- **Use LaunchDaemons with `UserName`, not LaunchAgents.** A LaunchAgent only runs while
  its user has a login session, and a service account never logs in. This is also why
  the role does not use the vendor's own `gateway install`, which writes a LaunchAgent.
- **Pin Podman's `TMPDIR`.** Podman puts its API socket under `$TMPDIR`, which is a
  `/var/folders/...` path under launchd and unset under `sudo`, so the VM and the gateway
  disagreed about where the socket was until it was fixed to an explicit path.
- **Reload plists rather than restarting them.** `launchctl kickstart` and the launchd
  module's `restarted` state reuse launchd's cached copy of the plist, so new environment
  variables are silently ignored. Unload and load instead.
- **Never put a Go `--format` template in `command:`.** Its value contains spaces, the
  module splits argv on whitespace, and the tool receives the fragments as separate
  arguments. Use `argv:` with `--format json` and parse the JSON. The symptom is a task
  that looks right and has never worked. The same braces break an ad-hoc `-a` for a
  second reason — Ansible templates the argument string first, and `{{range .Mounts}}`
  is a Jinja syntax error — so `--format json` is the answer there too.
- **A `command` that may delete something must not be `failed_when: false`.** Turning a
  failure into empty output turns "I could not find out" into "there is nothing there",
  which is the condition for deleting. Gate the destructive step on `rc == 0`.
- **Don't judge a scheduled job by its status.** Hermes reports a run as successful
  when the model returned text, including a run that lost its tools and said so. Watch
  the log for the failure itself; the job watchdog does that, and reruns the job once.
- **Check mode cannot judge a `command`-driven stage.** The module is skipped but still
  registers an empty `stdout`, so conditions that read it flip, and `skipping` on a task
  tells you nothing about whether its `when` matched. Where a dry run cannot answer,
  compare the rendered artefact against the live one instead.
- **A job that reads mail never gets the `memory` toolset.** In Hermes v0.23.5 a cron
  run is refused Holographic writes by contract, but the built-in `memory` tool
  (add/replace/remove on `MEMORY.md` and `USER.md`) has no cron check at all: the only
  thing stopping a scheduled run from writing memory is that its `enabled_toolsets`
  leaves `memory` out. Memory is in every session's system prompt, including chat turns
  that have `web` and GitHub, so a mail-reading job with that toolset would give mail
  text a way into every later conversation. The morning brief reads its dismissal notes
  from the `MEMORY.md` snapshot it already gets and has no memory tool, by design
  ([`hermes-jobs/lucius/morning-brief.md`](hermes-jobs/lucius/morning-brief.md)). Keep
  it that way, and check any new mail- or calendar-reading job's resolved toolsets for
  `memory` (and `skills`, `todo`) before it is resumed.

---

## What It Sets Up

| Tag | What it does |
| --- | --- |
| `power` | `pmset`: no sleep, display sleep 10 min, auto-restart after power loss, wake on LAN. Raises the GPU wired-memory limit (`iogpu.wired_limit_mb`) and installs a boot-time LaunchDaemon to reapply it, since `sysctl` does not persist |
| `user` | A hidden, non-admin account for the selected agent (`hermes`, or `lucius`), with no password and a `0700` home. It cannot log in at the login window and has no access to my Keychain, Dropbox, 1Password, browser profiles or SMB mounts — nor to the other agent's home |
| `packages` | `ollama`, `podman`, the `docker` CLI and `restic`, installed into my Homebrew (the binaries are world-executable, so `hermes` runs them without owning Homebrew) |
| `ollama` | Ollama as a LaunchDaemon running as `hermes`, bound to localhost only, one model loaded at a time with a 5-minute keep-alive. Pulls the local model and creates a 64k-context alias of it |
| `podman` | A Podman VM for `hermes`, started at boot by a LaunchDaemon. This is the sandbox for Alfred's tool commands; it is host-level and stays his, and an agent whose entry sets `sandbox: false` skips this tag entirely |
| `sandbox` | Builds `localhost/hermes-sandbox` in the Podman VM: `python:3.11-slim` plus `openssh-client`, `curl` and `jq`. Rebuilt only when its Containerfile changes |
| `agent` | Installs Hermes as the selected agent's user, renders its `~/.hermes/config.yaml` and `~/.hermes/.env` (secrets from that agent's 1Password vault), and runs its own gateway as a LaunchDaemon |
| `ssh` | Generates an ed25519 key for the agent and prints the public key, for read-only homelab access. Skipped for an agent with no `ssh_hosts`, which is why Lucius has no `.ssh` directory at all |
| `backup` | Host-level, and only on an explicit `--tags backup` with its own token: the nightly encrypted backup of both agents' state to the NAS. See [Nightly state backup](#nightly-state-backup) |

Every service is a **LaunchDaemon with `UserName` set to an agent's account**, not a
LaunchAgent. LaunchAgents only run while their user is logged in, and neither agent ever
logs in. This is also why the role does not use `hermes gateway install`, which writes a
LaunchAgent. One gateway daemon per agent, named after it
(`com.titanmanor.hermes-gateway`, `com.titanmanor.lucius-gateway`); `com.titanmanor.ollama`
and `com.titanmanor.podman-machine` are host-level and name `hermes` whichever agent is
being deployed.

Settings live in `hermes.config.yml`: host-level values at the top level, and one entry
per agent under `hermes_agents` (see [Two agents](#two-agents)). **Each agent's
`~/.hermes/config.yaml` on the mini is fully managed by Ansible**: anything changed with `hermes model`, `hermes setup` or a slash
command is overwritten on the next run. When Hermes writes a setting worth keeping (the
Slack home channel, for example), move it into `hermes.config.yml` and the template. If
the value identifies a person, a workspace or a host, keep the value itself in the
gitignored `inventory` as a `macmini` group var and reference it from
`hermes.config.yml`, the way the home channel IDs and `hermes_infra01_host` do: this
repo is public.

### Models

The default model is Anthropic (`hermes_model`). The local Ollama model is still
installed and reachable as the `ollama` provider, but it is not the default: on the base
M2 with the 64k context Hermes requires, a tool-using reply took around 20 minutes,
against about 10 seconds on Anthropic. Hermes routes auxiliary tasks (compression,
vision) to the main model, so nothing needs Nous Portal.

To go back to the local model, set `hermes_model_provider: custom` and re-run the
`agent` tag.

### Reaching homelab hosts

The agent's `~/.ssh` is mounted read-only into the sandbox at `/root/.ssh`, and
`~/.ssh/config` defines short aliases from `hermes_ssh_hosts`. Each target host runs
`setup-hermes-ro.sh` (in `titan-manor-ops`), which creates a `hermes-ro` account whose key
can only run a fixed list of status commands:

```bash
ssh infra01 help                # prints the allow-list itself

# health and load
ssh infra01 monitors            # Uptime Kuma: every monitor and its status
ssh infra01 monitor-events      # Kuma status changes, last 7 days, newest first
ssh infra01 monitor-inventory   # every Kuma monitor, including paused and group monitors
ssh infra01 containers          # name, state, health
ssh infra01 container-stats     # per-container CPU and memory
ssh infra01 failed-units        # failed systemd services
ssh infra01 uptime
ssh infra01 memory

# capacity
ssh infra01 disk
ssh infra01 disk-usage          # df by space and inodes, plus the largest directories
ssh infra01 lvm                 # volume group and logical volume sizes, unallocated space
ssh infra01 journal-usage
ssh infra01 apt-cache-usage

# docker storage
ssh infra01 docker-df           # images, containers, volumes, build cache
ssh infra01 docker-home-usage   # the compose bind-mounts, not Docker's own storage
ssh infra01 container-logs      # json log file SIZES by container ID, not contents
ssh infra01 image-drift         # two lists: declared image per project, then running name and image
```

`monitor-events` and `monitor-inventory` read Uptime Kuma's SQLite database directly,
read-only, through the container's own `sqlite3` — so they see history that `monitors`
cannot, and they fail with one explicit line when the `uptime-kuma` container is down
rather than returning an empty list that would read as "nothing wrong". Neither selects
a credential, notification or URL column, so a monitor's target address and its
notification webhooks never leave the host. `monitor-events` gives at most 200 changes
from the last 7 days, newest first, times in `America/Chicago`, each message truncated
to 120 characters; `monitor-inventory` gives type, `ACTIVE`/`PAUSED` and last heartbeat
(or `never`) for every monitor, which is how you find a monitor someone paused and
forgot.

`help` is the authoritative list and this block is only a copy of it, so check `help`
rather than this page after the script changes on a host. This copy was last checked
against live `help` on 2026-11-28, and matched it exactly: the same seventeen names,
compared as sets. Note also that the agent
knows only the commands its job prompt names, which is a separate list again and a
different one per job: of the seventeen here, `morning-digest` names fifteen and
`release-watch` names two. Neither names the two Kuma-database commands: both prompts
are closed-world ("they are the only ones available"), so adding a command to the host
changes nothing for a job until that job's prompt names it.
See [`hermes-jobs/`](hermes-jobs/).

All three of those lists are about **commands**. Facts about the homelab — what
`pihole` restarting at 07:00 means, which Pi-hole the `Pihole DNS` monitor actually
watches — live in none of them. They are in the `titan-manor-homelab` skill, which
Alfred loads for any homelab question, including the ones no job prompt covers. All of
this — the three lists, the skill, the commands — is Alfred's alone; Lucius has no
homelab commands to name and no homelab facts to load. See
[Knowledge and state](#knowledge-and-state) below; the rule of thumb is that a command
name belongs in a job prompt and a fact belongs in the skill.

Adding a host is three steps: run `setup-hermes-ro.sh` on it, put its address in the
gitignored `inventory` as a `macmini` group var (`hermes_<alias>_host`), then add a line
to `hermes_ssh_hosts` referencing that variable. Addresses stay out of this repo because
it is public. The first connection must record the host key from the Mac (the
aliases use `StrictHostKeyChecking yes`, so the sandbox never accepts a new key on its own):

```bash
sudo -u hermes -H ssh -o StrictHostKeyChecking=accept-new hermes-ro@<host> help
```

---

## Knowledge and state

### The four layers an agent reads, and which one wins

What reaches an agent's context comes from four layers with four different owners.
Keeping them apart is what stops a preference from quietly becoming a boundary, or a
learned fact from overwriting one.

| Layer | Where it lives | Owned by | Scope |
| --- | --- | --- | --- |
| **Global preferences** | `hermes-preferences.md` at the repo root, rendered into each `SOUL.md` as the `ansible-managed user preferences` block | **Michael**, through Ansible | every agent, identical text |
| **Role and boundaries** | each agent's `soul_block` in `hermes.config.yml`, rendered into `SOUL.md` as its own block below the preferences | **Ansible**, from this repo | one agent |
| **Project skills** | `skills/<category>/<skill>/SKILL.md` | **Ansible**, and locked so the agent cannot edit them | one agent, loaded on demand |
| **Learned memory** | Holographic (`memory_store.db`), `memories/MEMORY.md`, `memories/USER.md` | **the agent** | one agent |

Precedence, which the preferences block states in its own last line so the agent
reads the rule in the same breath as the preferences:

1. **Boundaries win.** A preference never licenses something a boundary forbids.
   "Keep Slack replies short" does not shorten "decline and say why".
2. **A job's own output format comes next.** A cron prompt that asks for a specific
   shape gets that shape, even where it cuts against the general style.
3. **Global preferences apply to everything else**, which is most ordinary
   conversation.

The ordering is physical as well as stated: the preferences block is written *above*
the per-agent block in `SOUL.md`, so an agent reads the general preferences first and
the thing that overrides them second.

**Agents never write the preferences file.** It is Ansible's, in the same way the
skills are. What an agent works out for itself belongs in its own memory, which is why
the two are separate rows above. Lucius has already learned "Fahrenheit, Chicago" into
Holographic on his own; that duplicate is left alone deliberately, because the layers
are allowed to agree and removing it would mean reaching into his memory store to make
a point.

The same file is deliberately plain markdown with nothing host-specific in it, so it
can later seed a global `~/.claude/CLAUDE.md` for Claude Code from the same source.
That is **not** set up, and nothing here reads it.

### Deployed 2026-12-04: the preferences block, both agents

Alfred `ok=24 changed=2`, Lucius `ok=16 changed=3`, in separate subshells with
their own tokens, each run's first task confirming the agent before it continued
(`agent=alfred ... vault=Hermes`, `agent=lucius ... vault=Lucius`).

Each deployed `SOUL.md` was read back whole and is **byte-identical** to the
render: Alfred `b58911c5…` (1667 bytes, was 916), Lucius `2402d295…` (2843 bytes,
was 2092), both still `0600` and owned by their own user. The repo cannot render a
whole `SOUL.md` on its own, because it deliberately does not own the stock persona
(see the fail-closed gate in `tasks/hermes.yml`), so the comparison was built from
each agent's live line 1 plus the two rendered blocks, and then checked against the
real file after the run.

Neither agent disturbed the other: Alfred's run left Lucius on pid 58713 with his
`config.yaml` and `SOUL.md` untouched, and Lucius's run left Alfred on the 71385 he
came up on. Both agents kept both of their jobs, with schedules and
`enabled_toolsets` unchanged. Alfred's `config.yaml` stayed `c3d0b655…`, his skill
stayed `c1790be2…` and still locked; Lucius's `config.yaml` stayed `2ed0b262…` and
his `.env` `ba42863e…`.

Two things worth knowing for next time:

- **`jobs.json` hashes move on their own.** Alfred's went `442d900a…` to `a482a64d…`
  and Lucius's `ebac7692…` to `35669190…` between 2026-12-02 and this run, with
  nothing deployed in between: the gateway writes run state into that file. Compare
  job *identity* across a deploy (ids, names, schedules, enabled, toolsets), not the
  file hash, or the scheduler firing mid-run will look like drift.
- **Lucius's `Start the Hermes gateway` reported `changed` where Alfred's reported
  `ok`.** The end state is healthy either way: `launchctl print` shows the daemon
  `running`, pid 71900, `last exit code = (never exited)`, and the fresh log carries
  only the known benign `slack_bolt` line and no scope warning. My own inference,
  not a confirmed cause: on 2026-12-02 his gateway was restarted by hand with
  `launchctl kickstart -k` rather than the role's `state: reloaded`, which plausibly
  left launchd state the module then reconciled. Not chased further, because nothing
  about the result is wrong.

The run was slow on both agents: the Mini was carrying a multi-day HandBrake x265
encode at load average 40 to 60. No process priorities were touched.

Four places hold what **Alfred** knows, and they have different owners. Putting
something in the wrong one is how a fact gets silently rewritten, or a baseline
silently lost.

| Where | Holds | Written by | Survives |
| --- | --- | --- | --- |
| `skills/homelab/titan-manor-homelab/SKILL.md` | standing facts: expected events, known-normal, how to read each command | **Ansible**, from this repo | everything; it is re-rendered on each run |
| `.hermes-state/` → `/state` in the sandbox | job state, one file per job (`/state/release-watch.json`) | the agent, at run time | a memory reset, a gateway restart, a sandbox rebuild |
| `memories/MEMORY.md`, `memories/USER.md` | whatever the agent chooses to remember | the agent | until the agent or `hermes memory reset` changes it |
| Holographic (`memory_store.db`) | agent-learned facts, recalled by keyword | the agent | as above; local SQLite, no external service |

**The skill is locked.** `hermes curator lock titan-manor-homelab` makes
`skill_manage`, `write_file`, `patch` and `terminal` all refuse to modify it, while
Ansible's own writes still work. What that buys is protection from the *agent*: these
are facts he is told to trust, so he should not be able to edit them into something
else and then rely on them.

It does **not** buy protection from the curator, because none is needed. `curator
status` reports the skill as `unmanaged (no provenance marker)`, and unmanaged skills
are "never auto-staled or archived" — the 7-day interval, the 14-day stale mark and the
30-day archive apply to curator-*managed* skills, which a local skill becomes only if
someone runs `hermes curator adopt`. So don't adopt it. If you ever do, the lock stops
content changes but `status` is the thing to re-read, because adoption is what puts a
skill on the archive clock.

Lock state is a per-skill flag in `skills/.usage.json`, which is how the role stays
idempotent without re-running the command.

**Skills live under a category.** The path is `skills/<category>/<skill>/SKILL.md`, not
`skills/<skill>/`. The whole tree is mounted read-only into the sandbox, so the agent
reads the file but cannot write it from a tool call even before the lock.

**A file the sandbox writes is yours on the Mac.** Verified on 2026-11-29: the agent
ran `touch /state/.probe` in the container as root, and on the Mac side the file is
`hermes:staff`, mode `0644`, in `~hermes/.hermes-state/`. Rootless Podman maps the
container's root to the VM user and virtio-fs maps that to `hermes`, so job state can
be read, corrected and backed up as ordinary `hermes` files — which is the whole point
of using a file rather than the agent's memory. Note that the agent's own `ls -l`
cannot see a dotfile; ask for `ls -la`, or check from the Mac.

**`/state` needs the container recreated, once.** `container_persistent: true`, so a
running sandbox keeps the mounts it was created with. The role inspects each `hermes-*`
container and removes only those whose mount list lacks `/state`; the gateway builds a
fresh one on next use. The containers are disposable: they run `sleep infinity`, and
everything that persists is a bind mount from the Mac.

I described this as self-limiting — once a container has the mount, the task finds
nothing. It was not, for a reason that had nothing to do with mounts: see "The guard
that removed a healthy container" below. Since the fix on 2026-11-30 the description
is accurate.

**SOUL.md keeps its stock text.** The role appends only a marker block, so a Hermes
upgrade that rewrites the persona costs one line to restore rather than a merge. Each
agent has its own marker and its own block: Alfred's points at the homelab skill,
Lucius's states the boundaries he must not cross.

**Lucius has two of the four.** No skill and no `/state` (see Two agents), so what he
knows is his own `memories/MEMORY.md` and `USER.md` plus his own Holographic store at
`~lucius/.hermes/memory_store.db` — a separate file from Alfred's, under a separate
account, with `cron_writes: false` for the same reason: conversation writes memory,
jobs write files. Nothing he learns can reach Alfred's stores, and nothing Alfred
learns reaches his.

---

## Prerequisites

These live outside the repo:

- **1Password vault `Hermes`**, containing one item, `Hermes Agent`, with the fields
  `slack_bot_token`, `slack_app_token`, `slack_allowed_users` and `anthropic_api_key`,
  plus `kuma_watchdog_push_url`: the push URL of the Uptime Kuma push monitor the job
  watchdog reports to (heartbeat interval about 15 minutes).
  Nothing in it is shared with the `homelab` vaults: the agent gets its own Slack app
  and its own Anthropic key, so either can be revoked on its own.
- **A 1Password service account** with **read-only access to the `Hermes` vault only**.
  A service account can read everything in any vault it is given, so it must not be
  given `homelab` or `homelab-private`. Its token is stored in my own 1Password account,
  not on the control node.
- **Slack app "Alfred"**: Socket Mode (no public URL), the bot scopes and events below,
  and a `/hermes` slash command (which also needs the `commands` scope). Home channel is
  `#oracle`. Lucius has his own app, his own `/lucius` command and `#briefing`.
- **Slack bot scopes and events**, which no part of this repo manages and which Hermes
  only sometimes complains about. Taken from its own manifest generator
  (`hermes_cli/slack_cli.py`), the base set is 16 scopes — `app_mentions:read`,
  `channels:history`, `channels:read`, `chat:write`, `commands`, `files:read`,
  `files:write`, `groups:history`, `groups:read`, `im:history`, `im:read`, `im:write`,
  `mpim:history`, `mpim:read`, `reactions:read`, `users:read` — and 7 bot events:
  `app_mention`, `message.channels`, `message.groups`, `message.im`, `message.mpim`,
  `reaction_added`, `reaction_removed`. Slack's own "assistant" view adds
  `assistant:write` plus `assistant_thread_started` and
  `assistant_thread_context_changed`; skip all three if the app does not use that view.
  Adding a scope takes effect only after **reinstalling** the app to the workspace.
- **Anthropic API key** with a monthly spend limit set in the Console. API usage is
  billed separately from a Claude subscription.
- **A Google Cloud project**, for Lucius's read-only mail and calendar, with the Gmail
  API and the Google Calendar API enabled, and **one** OAuth client: Desktop app type,
  **External** audience, **published to Production**. One client, not two, because the
  MCP server takes a single client id and secret even though two accounts consent to it.
  Production is not optional and is not about polish: in **Testing** status a test
  user's authorization expires seven days after consent and takes the refresh token with
  it. Mint the real tokens *after* publishing, because a token minted under Testing can
  keep its seven-day behaviour. `gmail.readonly` is a restricted scope, so expect either
  a verification prompt or an "unverified app" warning at consent; the warning is fine
  for his own accounts. If the mford.io Workspace restricts third-party API access
  (Admin console → Security → Access and data control → API controls), the client ID has
  to be allowed there, or the Workspace account's consent fails while the personal one
  succeeds. Google's "Use this client for an AI-powered agent" setting is **not** needed
  (this server only calls Google's REST APIs) and cannot be changed on an existing client
  after 2026-11-12, so leave it off rather than discovering the one-way door later.
- **Four more fields in the 1Password item `Lucius Agent`**: `google_oauth_client_id`,
  `google_oauth_client_secret`, and `google_credentials_personal` and
  `google_credentials_workspace`, each holding one account's credential JSON as produced
  by [`hermes-google-oauth.py`](hermes-google-oauth.py) on a machine with a browser.
- **A `#morning` Slack channel** with Lucius in it, its ID in the gitignored `inventory`
  as `lucius_morning_chat_id`, and the two Google addresses there too as
  `lucius_google_personal_email` and `lucius_google_workspace_email`.
- **For the nightly backup**: a 1Password vault `Agent Backup` read by its own
  service account, an SFTP user and shared folder on the NAS, a Kuma push monitor, and
  four inventory vars (plus the port if it is not 22). See [One-time setup](#one-time-setup).
- **Control node**: the 1Password CLI (`op` 2.18 or later) and the `community.general`
  and `community.crypto` collections from `requirements.yml`.

---

## Running It

The service account token is only needed for the `agent` tag, which renders
`~/.hermes/.env`. Every other tag runs without it. Run the stages that need it in a
**subshell**, so the token is never set in the shell you work in:

```bash
( read -rsp "Paste token, then Enter: " OP_SERVICE_ACCOUNT_TOKEN; echo; export OP_SERVICE_ACCOUNT_TOKEN
  ansible-playbook hermes-host.yml --tags agent --diff )
```

A full run includes the `agent` tag, so it needs the token the same way -- same
subshell, without `--tags agent`.

The subshell is the point, not a style preference. `export` followed by `unset`
leaves the token set in your shell if the run is interrupted before the `unset`
ever executes, and a leftover token silently breaks `main.yml` -- see below.

### Never share a shell with main.yml

The two playbooks authenticate to 1Password as **different principals**, and the
two must never be set up in the same shell:

| Playbook | Authenticates as | Needs | Can read |
| --- | --- | --- | --- |
| `main.yml` (`post_provision_tasks/add_ssh_keys.yml`) | you | `eval "$(op signin)"` | `homelab`, `homelab-private` |
| `hermes-host.yml --tags agent` | the Hermes service account | `OP_SERVICE_ACCOUNT_TOKEN` | `Hermes` only |

`OP_SERVICE_ACCOUNT_TOKEN` takes precedence over your own session, so while it is
set `op` **is** the service account. The four SSH keys live in `homelab` and
`homelab-private`, which that account deliberately cannot read, so a `main.yml` run
from a shell that still has the token exported fails every key lookup. Those lookups
are `no_log`, so the failure comes back censored and tells you very little -- which
is exactly why this is worth avoiding by construction rather than by remembering.

Check which identity is live before either run:

```bash
env | grep '^OP_'   # nothing for main.yml; only the token inside the agent subshell
op vault list       # you: Private, hermes, homelab, homelab-private, Shared
                    # service account: Hermes, and nothing else
```

If `op vault list` shows more than `Hermes` inside the subshell, or anything at all
before a `main.yml` run, check `env | grep '^OP_'`: `OP_CONNECT_HOST` and
`OP_CONNECT_TOKEN` take precedence over both the service account token and your own
session.

### On a fresh mini

Run the tags in order rather than all at once:

```bash
ansible-playbook hermes-host.yml --tags power --check --diff
ansible-playbook hermes-host.yml --tags power,user,packages
ansible-playbook hermes-host.yml --tags ollama      # pulls the local model, several GB
ansible-playbook hermes-host.yml --tags podman
ansible-playbook hermes-host.yml --tags agent,ssh   # needs the token
```

Do not dry-run the whole play with `--check`. In check mode the `hermes` user is not
created, so every later task that runs as `hermes` fails.

### Holographic on a rebuild

A rebuilt agent stops at "Stop unless the memory provider plugin is installed."
That is intended, and this is the manual step it points to.

**Why it stops.** The role installs Holographic at the commit in `memory_plugin_ref`
(`hermes.config.yml`), without `--force`. Hermes's install-time scan finds "caution"
patterns in that tree (154 at `715cee5b`). It accepts that verdict without asking
only when the tree is at the live catalog's reviewed pin. Our commit was that pin
when both agents installed it (Nov 28–29). The live catalog has pinned 0.41.0 since
mid-December, on every Hermes version, so the install says "BLOCKED: community source + caution verdict … use --force". The
role does not pass `--force`, because the flag would accept whatever any later scan
found, unread.

**When it does not stop.** An agent that already has the plugin skips the install.
An agent restored from an upgrade backup (`/var/db/hermes-upgrade-backup/`) gets
the plugin back from the tarball. Neither needs this step.

**The step.** Take the agent's user and gateway label from this table, and the ref
from `memory_plugin_ref`:

| Agent | User | Gateway label |
| --- | --- | --- |
| Alfred | `hermes` | `com.titanmanor.hermes-gateway` |
| Lucius | `lucius` | `com.titanmanor.lucius-gateway` |

1. Read the scan report in the failed task's output. The verdict must be
   **caution**, never **dangerous** (dangerous blocks even with `--force`). The
   finding count should match the 154 above. If either differs, stop: the tree is
   not the one that was reviewed.
2. Install it as the agent, with the same flags the role uses plus `--force`:
   ```bash
   sudo -iu hermes hermes plugins install holographic --ref <memory_plugin_ref> --yes-deps --no-enable --force < /dev/null
   ```
3. Compare the result with a copy you trust: the other agent's live copy, or the
   one in an upgrade backup or the nightly backup. Nothing but `.hermes-catalog.json`
   may differ:
   ```bash
   sudo diff -r -x .hermes-catalog.json /Users/hermes/.hermes/plugins/holographic /Users/lucius/.hermes/plugins/holographic
   sudo -iu hermes hermes plugins list --plain --no-bundled   # holographic at catalog:community@<first 8 of the ref>
   ```
4. Restart the gateway. It started earlier in the run, before the plugin existed:
   ```bash
   sudo launchctl kickstart -k system/com.titanmanor.hermes-gateway
   ```
5. Rerun the agent's `--tags agent` deploy (its own subshell, its own token). It now
   finds the plugin and skips the install. The next job run logs "Memory provider
   'holographic' activated" in `~/.hermes/logs/agent.log`.

If you move `memory_plugin_ref` to the catalog's current pin instead, the install
passes without `--force`. That is a plugin upgrade, though: test it the way C2 in
`hermes-upgrade-1.0.3.md` tested Hermes, not on a rebuild day.

---

## Nightly state backup

Everything the role writes comes back from git and 1Password on a rebuild. What
does not is what the agents built up themselves and a few one-time
authorisations: conversation history, Lucius's dismissal notes, the five jobs
(with their toolsets, skills and delivery targets, which the CLI cannot set),
Alfred's homelab SSH identity, and the Google credential files as the server
last rewrote them. Before this existed, the only copies were the upgrade
tarballs in `/var/db/hermes-upgrade-backup/`, on the same disk.

`com.titanmanor.hermes-backup` is a root LaunchDaemon, outside both agents, that
runs [`hermes-backup.py`](roles/hermes_host/files/hermes-backup.py) at 03:30:

1. For each agent, **as that agent** (`sudo -n -u`), it copies the paths in
   `hermes_backup.paths` into `/var/db/hermes-backup/staging/<user>/`. Every
   SQLite database is copied with SQLite's online backup API, from a read-only
   connection where SQLite allows one, and the copy must pass
   `PRAGMA quick_check`. No gateway is paused. Running as the agent means no file
   in an agent's home can end up owned by root; the one visible effect is that a
   closed WAL database (Alfred's `memory_store.db`, today) gains the empty `-wal`
   and `-shm` files any reader creates, owned by the agent.
2. It backs the staging tree up with restic, to the NAS over SFTP, as host
   `mac-mini-agents` with tag `nightly`.
3. It keeps 14 daily, 8 weekly and 6 monthly snapshots. On Sundays it also prunes
   and reads back 10% of the data (`restic check --read-data-subset`).
4. It deletes the staging tree and reports to its own Uptime Kuma push monitor,
   `down` with the reason on any failure.

Its log is `/var/log/hermes-backup.log`. It never writes inside an agent's home
and never touches a gateway, a job or a config file.

**What is in it**, per agent, relative to the home: `memories/`,
`memory_store.db`, `state.db`, `kanban.db`, `sessions/`, `cron/` (jobs,
deliveries, executions, output), `SOUL.md`, `config.yaml` (to compare, not to
restore), the skill lock and curator files, `state/rich_sent_index.json`,
`spawn-ledger.json`, `source-checks/`, `plugins/holographic` with its install
metadata, `google-credentials/`, `logs/`, `~/.hermes-state` and `~/.ssh`. About
95 MB is staged a night before deduplication (Alfred about 45 MB, Lucius about 53 MB),
most of it the two Holographic copies (about 32 MB each) and the two `state.db` files.
After the first snapshot restic stores only what changed: 1.3 MiB on the second night.

**What is not**, on purpose: `.env` and `auth.json` (1Password is their source,
and a backup without them is one less copy of every API key), the Hermes code,
`installs/`, `tools/`, `cache/`, Ollama's models and the Podman VM (the role
rebuilds all of them), and the backup's own SFTP key (a rebuilt host gets a new
one). Lucius's `state.db` and logs do hold mail and calendar snippets: restic
encrypts everything before it leaves the mini, and the NAS and S3 only ever see
ciphertext.

**Why not `hermes backup`.** Hermes has its own archive command, and its
exclusion list is maintained upstream, which is its real advantage: a new
release that adds state is covered without anyone noticing. It also puts `.env`
and `auth.json` in the archive, writes zip files into the agent's home, and knows
nothing of `~/.hermes-state` or `~/.ssh`. The explicit list is the price of
leaving secrets out, so **review `hermes_backup.paths` on every Hermes upgrade.**

### One-time setup

- **The NAS.** A dedicated shared folder and a local user with read/write on
  that folder only, No Access on every other share, SFTP allowed, and DSM and
  every other application denied. Enable User Home, so the user has a home to
  hold its `.ssh/authorized_keys` for key sign-in. Add the folder to the existing
  Cloud Sync task to S3 (upload only, never delete), so an offsite copy follows
  without another job. Deletions do not propagate, so the S3 copy keeps pruned
  data; at a few MB a night that does not matter. The repository path is the one
  the SFTP server shows, `/<share>/<folder>/restic`.
- **1Password.** A vault `Agent Backup` with one item, `Agent Backup`, and two
  fields: `restic_password` (long and random; also keep a copy in your own vault,
  because a restore must not depend on the service account) and
  `kuma_backup_push_url`. A service account with read-only access to that vault
  and nothing else. Neither agent's vault holds the key, because one backup
  holds both agents' data.
  Store the push URL **without** its query string (it ends in
  `/api/push/<token>`): the script replaces any query with its own `status`,
  `msg` and `ping`.
- **Uptime Kuma.** A push monitor with a heartbeat interval of 26 hours.
- **The inventory**, as `macmini` group vars, because each of them names the NAS:
  `hermes_backup_sftp_host` (the NAS address), `hermes_backup_sftp_host_key` (the
  output of `ssh-keyscan -t ed25519 <nas>` without its first field, its
  fingerprint checked against the NAS's own), `hermes_backup_sftp_user` (the SFTP
  user above), `hermes_backup_repo_path` (the repository path above), and
  `hermes_backup_sftp_port` if it is not 22. The play stops early if any of the
  first four is missing.

### Deploying it

`restic` is in `hermes_brew_packages`, so it arrives with `--tags packages`,
which needs no token. The backup itself runs **only** on an explicit
`--tags backup`: the tag `never` keeps it out of full runs and `--tags hermes`
runs, whose tokens could not read its vault anyway.

```bash
ansible-playbook hermes-host.yml --tags packages
( read -rsp "Paste the Agent Backup token, then Enter: " OP_SERVICE_ACCOUNT_TOKEN; echo; export OP_SERVICE_ACCOUNT_TOKEN
  ansible-playbook hermes-host.yml --tags backup --diff )
```

The first run prints the host's new public key and then stops at "Check the
restic repository", because the NAS does not know the key yet. Add it to the
backup user's `~/.ssh/authorized_keys` on the NAS and run the same command
again: it initialises the repository (restic exits 10 for a repository that does
not exist, and only then) and loads the daemon. Loading never starts a run.

### First run and checking it

Before the first night, stage once without restic and look at what would go:

```bash
sudo /usr/bin/python3 -I /usr/local/libexec/hermes-backup.py \
  --config /usr/local/etc/hermes-backup/config.json --dry-run --keep-staging
sudo tail -5 /var/log/hermes-backup.log
sudo du -sh /var/db/hermes-backup/staging/*
sudo rm -rf /var/db/hermes-backup/staging   # it holds plaintext copies
```

restic as the daemon runs it, for the commands below (the repository URL comes
from the root-only `config.json`, so it is never typed or tracked):

```bash
rr() { sudo env RESTIC_REPOSITORY="$(sudo /usr/bin/python3 -I -c 'import json; print(json.load(open("/usr/local/etc/hermes-backup/config.json"))["repository"])')" \
  RESTIC_PASSWORD_FILE=/usr/local/etc/hermes-backup/restic_password \
  RESTIC_CACHE_DIR=/var/db/hermes-backup/cache HOME=/var/root \
  /opt/homebrew/bin/restic -o 'sftp.command=/usr/bin/ssh -F /usr/local/etc/hermes-backup/ssh_config agent-backup-nas -s sftp' "$@"; }
```

Then either wait for 03:30, or start one real run that keeps its staging tree,
which the restore check below compares against:

```bash
sudo /usr/bin/python3 -I /usr/local/libexec/hermes-backup.py \
  --config /usr/local/etc/hermes-backup/config.json --keep-staging
sudo tail -5 /var/log/hermes-backup.log        # "snapshot <id>: ..."
rr snapshots
rr stats --mode raw-data                         # the repository's size on the NAS
rr check --read-data                             # the whole repository, while it is small
```

After a night, the daemon's own run: `sudo tail -5 /var/log/hermes-backup.log`
and `sudo launchctl print system/com.titanmanor.hermes-backup | grep -E 'state =|last exit'`.

### Restore check

After the first real backup, then once a quarter: restore a snapshot as root into
a scratch folder and compare every file's checksum with the staging tree that
run backed up. Compare against **that run's** staging tree (`--keep-staging`
above): a tree staged later differs in every file the agents wrote in between
(`state.db`, logs, `cron/output`), which says nothing about the backup.

```bash
SNAP=<id from the log>
R=/var/tmp/agent-restore-check
S=/private/var/db/hermes-backup/staging
sudo install -d -m 0700 -o root -g wheel "$R"
rr restore "$SNAP:$S" --target "$R"
sums() { sudo /bin/sh -c 'cd "$1" && find . -type f -print0 | sort -z | xargs -0 shasum -a 256' sh "$1"; }
diff <(sums "$S") <(sums "$R") && echo "match: $(sums "$R" | wc -l) files"
sudo stat -f '%N %Su %Sp' "$R"/* "$S"/*          # each agent's tree still its own, 0700
sudo find "$R" -name '*.db' -exec /usr/bin/python3 -I -c 'import sqlite3, sys
for f in sys.argv[1:]:
    print(f, sqlite3.connect("file:%s?immutable=1" % f, uri=True).execute("PRAGMA integrity_check").fetchone()[0])' {} +
sudo rm -rf "$R" "$S"                              # both hold plaintext copies
```

`diff` prints nothing and the line `match: N files` follows; every database
reports `ok`. Anything else is a failed backup, whatever the log says. A backup
nobody has restored is a hope.

### Restoring

Onto a host where the role has already run for both agents, on the **same pinned
Hermes commit** the snapshot was taken on (`state.db` carries a schema version):

1. Stop both gateways, so nothing rewrites `jobs.json` or a database underneath
   the restore:
   ```bash
   sudo launchctl bootout system/com.titanmanor.hermes-gateway
   sudo launchctl bootout system/com.titanmanor.lucius-gateway
   ```
2. Restore into a scratch folder. On a rebuilt host the backup daemon's own key
   is new, so authorise it on the NAS first, or restore from the controller with
   your own NAS login and the password from your vault:
   ```bash
   rr restore latest:/private/var/db/hermes-backup/staging --target /var/tmp/agent-restore   # rr: see "First run"
   ```
3. Put each agent's tree back, owned by that agent. The role does not pin UIDs,
   so copy by name, never by number. `config.yaml` stays the role's:
   ```bash
   sudo rsync -a --exclude .hermes/config.yaml /var/tmp/agent-restore/hermes/ /Users/hermes/ && sudo chown -R hermes:staff /Users/hermes/.hermes /Users/hermes/.hermes-state /Users/hermes/.ssh
   sudo rsync -a --exclude .hermes/config.yaml /var/tmp/agent-restore/lucius/ /Users/lucius/ && sudo chown -R lucius:staff /Users/lucius/.hermes
   sudo rm -rf /var/tmp/agent-restore
   ```
4. Start the gateways with `launchctl bootstrap`, then run the toolset guard for
   both agents. `hermes cron list` as each user must show the same five job IDs,
   with the toolsets, skills, delivery targets and `wrap_response` the backup
   had. Do not run a job by hand to test it; the next scheduled run is the test.

Restoring `jobs.json` is what keeps the job IDs, and with them every reference
in `hermes-jobs/`. Recreated by hand, each job gets a new ID and needs its
`enabled_toolsets` set through the gateway API again.

### Rebuilding on new hardware

Rough times, for a new Mac mini or Mac Studio running both agents:

| Step | Time |
| --- | --- |
| If the old mini still runs, stop both its gateways **first**: two gateways on one Slack app both answer, and both run every job | 5 min |
| macOS setup, admin account, Remote Login, updates; decide FileVault; `sudo mdutil -i off /System/Volumes/Data` (no playbook sets either) | 1 to 2 h |
| Update the host in the inventory; authorise the controller's SSH key | 15 min |
| `main.yml --limit macmini` (Homebrew, which the agent stack installs into) | 45 to 90 min |
| `hermes-host.yml` for Alfred, tag by tag as in [On a fresh mini](#on-a-fresh-mini); it stops at the Holographic check, so do [Holographic on a rebuild](#holographic-on-a-rebuild), comparing against the copy in the backup | 1.5 to 2 h |
| `hermes-host.yml -e hermes_agent=lucius`, same Holographic step | 45 min |
| `--tags packages`, then `--tags backup` with the Agent Backup token; authorise the new key on the NAS | 20 min |
| Restore, as above | 30 min |
| Alfred's SSH: the restored key and `known_hosts` work as they are. Only without a backup: authorise the new key with `setup-hermes-ro.sh` on infra01 and seed `known_hosts` after checking the fingerprint | 0 to 20 min |
| Check: guard, a Slack message to each agent, the watchdog's push; the next morning, the 07:30 to 08:00 runs | 30 min, then the next morning |

About one working day, plus the next morning. What stays manual either way:
macOS itself, FileVault and its unlock after a power cut, Spotlight off, the
Holographic `--force` review, pasting each service-account token, and the NAS
key. Google consent in a browser (`hermes-google-oauth.py`) is needed only if a
refresh token was revoked, and Slack only if a token was rotated.

---

## Checking It

```bash
sudo launchctl print system/com.titanmanor.hermes-gateway | grep -E 'state =|last exit'
sudo tail -30 /Users/hermes/Library/Logs/hermes-gateway.log
sudo -u hermes -H /Users/hermes/.local/bin/hermes doctor
```

`hermes doctor` run through `sudo` does not inherit the gateway's `DOCKER_HOST`, so it
always reports the Docker daemon as not running. Check the sandbox directly instead:

```bash
sudo -u hermes -H env DOCKER_HOST=unix:///Users/hermes/.cache/podman-tmp/podman/podman-machine-default-api.sock \
  /opt/homebrew/bin/docker version | grep -A2 '^Server'
```

The warm-up and the watchdog:

```bash
sudo -u hermes env -i HOME=/Users/hermes TMPDIR=/Users/hermes/.cache/podman-tmp/ PATH=/opt/homebrew/bin:/usr/bin:/bin \
  podman machine ssh -- 'systemctl --user is-active podman.service; systemctl --user show podman.service -p ExecStart --value'
sudo launchctl print system/com.titanmanor.hermes-watchdog | grep -E 'state =|last exit|run interval'
sudo tail -20 /var/log/hermes-watchdog.log
```

End to end: ask Alfred to run `uname -a`. The answer should be Linux on `aarch64` (the
Podman VM), not Darwin.

---

## Troubleshooting

**Logs** are in `/Users/hermes/Library/Logs/`: `hermes-gateway.log`, `ollama.log`,
`podman-machine.log`.

**The Podman socket path is pinned.** Podman puts its API socket under `$TMPDIR`, which
is a `/var/folders/...` path under launchd and unset under `sudo`, so the two disagreed
about where the socket was. `hermes_podman_tmpdir` fixes `$TMPDIR` for the VM, and the
gateway's `DOCKER_HOST` points at
`/Users/hermes/.cache/podman-tmp/podman/podman-machine-default-api.sock`.

**Plist changes need a reload, not a restart.** `launchctl kickstart` and the launchd
module's `restarted` state reuse launchd's cached copy of the plist, so new environment
variables are silently ignored. The handlers use `state: reloaded` (unload and load). If
you edit a plist by hand, reload it the same way:

```bash
sudo launchctl bootout system/com.titanmanor.podman-machine
sudo launchctl bootstrap system /Library/LaunchDaemons/com.titanmanor.podman-machine.plist
```

**Podman VM stuck in "Currently starting".** `podman machine stop` then hangs forever,
because it waits for the start to finish. Kill the `hermes` user's VM processes and
reload the daemon:

```bash
sudo pkill -u hermes -f 'krunkit|gvproxy|podman'
sudo launchctl bootout system/com.titanmanor.podman-machine 2>/dev/null
sudo launchctl bootstrap system /Library/LaunchDaemons/com.titanmanor.podman-machine.plist
```

If Podman will not run reliably without a logged-in user, set
`hermes_terminal_backend: local`. Tool commands then run directly as `hermes`, which is
still isolated from my own account.

**The inventory connects to the mini over Wi-Fi.** Nothing in this playbook touches
Wi-Fi: an earlier version turned it off and cut its own SSH connection mid-run.
