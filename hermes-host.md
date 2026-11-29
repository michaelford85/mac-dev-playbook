# Hermes Agent Host (Mac mini)

`hermes-host.yml` turns the Mac mini into an always-on host for the
[Hermes Agent](https://hermes-agent.nousresearch.com/docs). The agent is reached
through Slack ("Alfred" in The Cave workspace) and runs its tool commands in a
sandboxed Linux container.

It is a separate playbook from `main.yml` on purpose. `main.yml` configures my own
account (dotfiles, Dock, apps); this playbook configures a dedicated service account
and its background services. Keeping them apart means a `main.yml` run never restarts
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
  end

  subgraph cloud["Model provider"]
    anthropic["Anthropic API<br/>default model"]
  end

  subgraph nuc["Ansible control node (NUC)"]
    playbook["mac-dev-playbook<br/>hermes-host.yml"]
    op["1Password CLI<br/>service account, Hermes vault read-only"]
  end

  subgraph mini["Mac mini, always on"]
    subgraph hermesuser["hermes user: hidden, non-admin, no login"]
      gateway["Hermes gateway<br/>LaunchDaemon"]
      cron["Scheduler<br/>morning-digest 07:30 CT<br/>release-watch Mon 07:45 CT"]
      ollama["Ollama<br/>optional local model, localhost only"]
      sshkey[("~/.ssh<br/>agent key + host aliases")]
      subgraph vm["Podman VM"]
        sandbox["Tool sandbox container<br/>python:3.11-slim + ssh, curl, jq"]
      end
    end
  end

  subgraph infra["infra01, Docker host"]
    ro["hermes-ro account<br/>forced-command SSH allow-list"]
    helpers["Fixed root helpers via sudo<br/>docker ps / stats, Kuma metrics"]
    docker["Docker containers<br/>Jellyfin, Pi-hole, Uptime Kuma, ..."]
  end

  alfred <--> you
  gateway -- "outbound WebSocket" --> alfred
  gateway -- "prompts + tool calls" --> anthropic
  gateway -.-> ollama
  cron --> gateway
  gateway -- "posts results" --> oracle
  gateway -- "runs tool commands" --> sandbox
  sshkey -. "mounted read-only" .-> sandbox
  sandbox -- "ssh infra01 monitors" --> ro
  ro --> helpers
  helpers --> docker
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
- **Scheduled work posts into one channel.** Hermes has its own scheduler, which is why
  the mini is configured never to sleep, and results go to the home channel rather than
  a DM so there is a visible history. The jobs themselves are created in Hermes, not by
  this playbook — Ansible's part is keeping the machine awake and the gateway running.
- **Nothing here is configured by hand.** A separate Linux control node owns the whole
  configuration, and secrets are read from 1Password at run time and rendered straight
  into the service account's `~/.hermes/.env`, so they are never committed to this repo
  and never pasted into a file by a person.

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

`release-watch` also keeps state of its own — the last version it reported for each
project — in Hermes's memory rather than in any file, so a rebuilt host re-baselines
on its first run.

---

## Security Model

| Layer | What it prevents |
| --- | --- |
| A dedicated `hermes` account: hidden, non-admin, no password, cannot log in at the login window | No route to the owner's Keychain, files, Dropbox, 1Password, browser profiles or SMB mounts. A compromised agent is confined to its own home directory. |
| Tool commands run in a Podman sandbox container, never on macOS | A mistaken or destructive command hits a disposable Linux container. Nothing the model runs can write to the Mac's filesystem. |
| Outward access is forced-command SSH only: `restrict`, `from=` pinned to the Mac mini, and a root-owned `authorized_keys` | The key can run only named status commands, only from this one host, and the account it belongs to cannot edit its own authorization. No shell, no port forwarding, no agent forwarding. |
| Fixed, argument-free `sudo` helpers on the target host instead of Docker group membership | Membership of the `docker` group is root-equivalent, so the read-only account is kept out of it. The helpers take no arguments, so there is nothing to inject. |
| Secrets come from a 1Password service account with read-only access to a single vault, rendered at run time | A leaked token cannot reach the owner's other vaults. No secret is committed to this repo, and none is written into a file by hand. |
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

---

## What It Sets Up

| Tag | What it does |
| --- | --- |
| `power` | `pmset`: no sleep, display sleep 10 min, auto-restart after power loss, wake on LAN. Raises the GPU wired-memory limit (`iogpu.wired_limit_mb`) and installs a boot-time LaunchDaemon to reapply it, since `sysctl` does not persist |
| `user` | A hidden, non-admin `hermes` account with no password. It cannot log in at the login window and has no access to my Keychain, Dropbox, 1Password, browser profiles or SMB mounts |
| `packages` | `ollama`, `podman` and the `docker` CLI, installed into my Homebrew (the binaries are world-executable, so `hermes` runs them without owning Homebrew) |
| `ollama` | Ollama as a LaunchDaemon running as `hermes`, bound to localhost only, one model loaded at a time with a 5-minute keep-alive. Pulls the local model and creates a 64k-context alias of it |
| `podman` | A Podman VM for `hermes`, started at boot by a LaunchDaemon. This is the sandbox for the agent's tool commands |
| `sandbox` | Builds `localhost/hermes-sandbox` in the Podman VM: `python:3.11-slim` plus `openssh-client`, `curl` and `jq`. Rebuilt only when its Containerfile changes |
| `agent` | Installs Hermes as `hermes`, renders `~/.hermes/config.yaml` and `~/.hermes/.env` (secrets from 1Password), and runs the gateway as a LaunchDaemon |
| `ssh` | Generates an ed25519 key for `hermes` and prints the public key, for read-only homelab access |

Every service is a **LaunchDaemon with `UserName` set to `hermes`**, not a LaunchAgent.
LaunchAgents only run while their user is logged in, and `hermes` never logs in. This is
also why the role does not use `hermes gateway install`, which writes a LaunchAgent.

Settings live in `hermes.config.yml`. **`~/.hermes/config.yaml` on the mini is fully
managed by Ansible**: anything changed with `hermes model`, `hermes setup` or a slash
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
watches — live in none of them. They are in the `titan-manor-homelab` skill, which the
agent loads for any homelab question, including the ones no job prompt covers. See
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

Four places hold what the agent knows, and they have different owners. Putting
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
fresh one on next use. It is self-limiting — once a container has the mount, the task
finds nothing. The containers are disposable: they run `sleep infinity`, and everything
that persists is a bind mount from the Mac.

**SOUL.md keeps its stock text.** The role appends only a marker block pointing at the
skill, so a Hermes upgrade that rewrites the persona costs one line to restore rather
than a merge.

---

## Prerequisites

These live outside the repo:

- **1Password vault `Hermes`**, containing one item, `Hermes Agent`, with the fields
  `slack_bot_token`, `slack_app_token`, `slack_allowed_users` and `anthropic_api_key`.
  Nothing in it is shared with the `homelab` vaults: the agent gets its own Slack app
  and its own Anthropic key, so either can be revoked on its own.
- **A 1Password service account** with **read-only access to the `Hermes` vault only**.
  A service account can read everything in any vault it is given, so it must not be
  given `homelab` or `homelab-private`. Its token is stored in my own 1Password account,
  not on the control node.
- **Slack app "Alfred"** in The Cave: Socket Mode (no public URL), the bot scopes and
  events in its manifest, and a `/hermes` slash command (which also needs the `commands`
  scope). Home channel is `#oracle`.
- **Anthropic API key** with a monthly spend limit set in the Console. API usage is
  billed separately from a Claude subscription.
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
