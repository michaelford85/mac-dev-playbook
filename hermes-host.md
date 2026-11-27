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
Slack home channel, for example), move it into `hermes.config.yml` and the template.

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
ssh infra01 containers    # also: uptime disk memory container-stats failed-units help
```

Adding a host is two steps: run `setup-hermes-ro.sh` on it, then add a line to
`hermes_ssh_hosts`. The first connection must record the host key from the Mac (the
aliases use `StrictHostKeyChecking yes`, so the sandbox never accepts a new key on its own):

```bash
sudo -u hermes -H ssh -o StrictHostKeyChecking=accept-new hermes-ro@<host> help
```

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

**The inventory connects over Wi-Fi** (`10.0.40.42`). Nothing in this playbook touches
Wi-Fi: an earlier version turned it off and cut its own SSH connection mid-run.
