<img src="https://raw.githubusercontent.com/geerlingguy/mac-dev-playbook/master/files/Mac-Dev-Playbook-Logo.png" width="250" height="156" alt="Mac Dev Playbook Logo" />

# Mac Development Ansible Playbook

[![CI][badge-gh-actions]][link-gh-actions]

This playbook installs and configures most of the software I use on my Mac for web and software development. Some things in macOS are slightly difficult to automate, so there are still a few manual installation steps—but they’re all documented here.

---

## Prerequisites

> **These are the macOS steps**, for running the playbook against the Mac you are sitting at.
> If Ansible runs from a Linux control node — which is the setup this fork actually uses —
> see [Setting up a New Control Node](#setting-up-a-new-control-node) instead.

Before installing Ansible or running this playbook, make sure the following tools are installed and configured **in this order**.

### 1. Install Apple Command Line Tools

```bash
xcode-select --install
```

### 2. Install Homebrew

Homebrew is required for managing system packages and dependencies.

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

After installation, ensure Homebrew is on your `PATH` (Apple Silicon Macs):

```bash
echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile
source ~/.zprofile
```

### 3. Install pyenv

`pyenv` is used to manage Python versions cleanly and avoid coupling this project to a specific system Python version.

```bash
brew install pyenv
```

Add pyenv to your shell. The durable home for this is the **`.zshrc` in your dotfiles
repo**, not `~/.zprofile`. `~/.zprofile` is not managed by this playbook — it is absent
from `dotfiles_files`, and the `main.yml` tasks that once wrote to it are commented out —
so anything added there is invisible to `drift.yml` and lost on a rebuild. Commit this to
the dotfiles repo instead:

```zsh
# pyenv -- installed via Homebrew (see homebrew_installed_packages).
export PYENV_ROOT="$HOME/.pyenv"
command -v pyenv >/dev/null && eval "$(pyenv init - zsh)"
```

The `dotfiles` tag links that file to `~/.zshrc`. There is no `PATH` line because
Homebrew puts pyenv at `/opt/homebrew/bin/pyenv`, already on `PATH` via `brew shellenv`
— `$PYENV_ROOT/bin` only exists with the git-clone install method.

The steps below need pyenv working *now*, before the playbook has ever run and linked
your dotfiles, so enable it in the current shell:

```bash
eval "$(pyenv init - zsh)"
```

Do not also append it to `~/.zprofile` — once the dotfiles land, pyenv would be
initialised twice.

### 4. Install the Latest Stable Python Version

Install the latest stable Python version available via pyenv:

```bash
pyenv install --list | grep -E "^[[:space:]]*[0-9]+\\.[0-9]+\\.[0-9]+$" | tail
```

Then install and activate it locally:

```bash
pyenv install <latest_version>
pyenv local <latest_version>
```

This creates a `.python-version` file in the repository and ensures a consistent Python runtime.

### 5. Create a Project Virtual Environment

Create and activate a virtual environment **inside the project directory** using the pyenv-managed Python version:

```bash
python -m venv .venv
source .venv/bin/activate
```

From this point on, all Python and Ansible commands should be run inside this virtual environment.

---

## Install Ansible

With the virtual environment activated, install Ansible in a way that is **independent of any hardcoded Python version**:

```bash
pip install --upgrade pip
pip install ansible-core
```

You can verify the installation with:

```bash
ansible --version
```

---

## Installation

1. Clone or download this repository to your local machine.
2. Activate the virtual environment:

   ```bash
   source .venv/bin/activate
   ```

3. Install required Ansible roles and collections:

   ```bash
   ansible-galaxy install -r requirements.yml
   ```

4. Put a config profile in place. **`config.yml` is required** — the playbook fails
   immediately without it rather than silently falling back to `default.config.yml`:

   ```bash
   cp config_personal.yml config.yml
   ```

5. Run the playbook against a specific host or group:

   ```bash
   ansible-playbook main.yml --limit macbook --ask-become-pass
   ```

   Enter your macOS account password when prompted for the **BECOME** password.

> **On destructive tasks:** the `cleanmac` role empties `~/.Trash`, deletes
> `~/Library/Caches`, and removes every `.dmg` from `~/Downloads`. It is gated behind
> `configure_cleanmac`, which defaults to `false`, so a normal run never touches it.
> Opt in deliberately:
>
> ```bash
> ansible-playbook main.yml --limit macbook --tags cleanmac -e configure_cleanmac=true
> ```

> **Note**: If Homebrew-related tasks fail, you may need to accept Xcode’s license or resolve a Brew issue. Run:
>
> ```bash
> brew doctor
> ```

---

## Setting up a New Control Node

Ansible runs from a Linux control node, not from the Macs. Almost nothing needs to be
copied — most of it rebuilds from `requirements.yml` and a virtualenv. What actually has
to be carried is short:

| Must be carried | Source | Rebuilds on its own |
| --- | --- | --- |
| `config_personal.yml`, `config_work.yml` | Dropbox | `.venv/` |
| `inventory` | Dropbox | `collections/`, `roles/` (except `roles/cleanmac`, which is tracked) |
| `~/.ansible-vault-pass` | 1Password | `drift-reports/` (disposable) |
| `~/.ssh/fordlab.pem` | 1Password | |

All four carried items are gitignored on purpose, so cloning the repo gets you none of them.

**1. Base tooling.** Ubuntu 22.04 ships Python 3.10, but this repo runs on **3.13.12**, so
install it with pyenv. Build dependencies first — without them pyenv compiles a Python
missing `ssl`, `sqlite3` or `lzma`, and the failure surfaces much later as an obscure import
error:

```bash
sudo apt update && sudo apt install -y build-essential curl git libssl-dev zlib1g-dev \
  libbz2-dev libreadline-dev libsqlite3-dev libncursesw5-dev xz-utils tk-dev \
  libxml2-dev libxmlsec1-dev libffi-dev liblzma-dev
curl -fsSL https://pyenv.run | bash
```

Add pyenv to the shell (bash on Ubuntu, not zsh):

```bash
echo 'export PYENV_ROOT="$HOME/.pyenv"' >> ~/.bashrc
echo '[[ -d $PYENV_ROOT/bin ]] && export PATH="$PYENV_ROOT/bin:$PATH"' >> ~/.bashrc
echo 'eval "$(pyenv init - bash)"' >> ~/.bashrc
exec "$SHELL"
```

Then install the version and pin it. Run `pyenv local` inside the cloned repo (step 3), since
it writes a `.python-version` file there:

```bash
pyenv install 3.13.12
pyenv --version && python --version   # expect pyenv 2.6.x and Python 3.13.12
```

**2. A GitHub key for this machine.** Keys are per-machine — note the `_<host>` suffix:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/michaelford85_github_<host>.pem -C "michaelford85_github_<host>"
```

Add the `.pub` to GitHub, store the private key in the `homelab-private` 1Password vault, then
clone. (The repo is public, so `https://` works for read-only.)

```bash
git clone git@github.com:michaelford85/mac-dev-playbook.git ~/git-workspace/mac-dev-playbook
cd ~/git-workspace/mac-dev-playbook
```

**3. Restore the gitignored files** from Dropbox, and pick a profile:

```bash
cp /path/to/Dropbox/config_personal.yml /path/to/Dropbox/config_work.yml /path/to/Dropbox/inventory .
cp config_personal.yml config.yml
```

Pin the Python version for this directory now that the repo exists:

```bash
pyenv local 3.13.12 && python --version
```

**4. Install the 1Password CLI.** The two secrets below come from 1Password, so `op` has to
exist first. The architecture appears twice in the repo definition, so derive it rather than
hardcoding `amd64`:

```bash
ARCH=$(dpkg --print-architecture)
curl -sS https://downloads.1password.com/linux/keys/1password.asc | sudo gpg --dearmor --output /usr/share/keyrings/1password-archive-keyring.gpg
echo "deb [arch=$ARCH signed-by=/usr/share/keyrings/1password-archive-keyring.gpg] https://downloads.1password.com/linux/debian/$ARCH stable main" | sudo tee /etc/apt/sources.list.d/1password.list
sudo apt update && sudo apt install -y 1password-cli
```

Then add the account and start a session. `op account add` asks for your sign-in address,
email, and **Secret Key** — that last one is on your 1Password Emergency Kit, not in the app.
Note the `eval`: `op signin` prints shell commands rather than running them.

```bash
op account add
eval "$(op signin)"
```

Sessions expire after about 30 minutes idle, so re-run `eval "$(op signin)"` if a later `op`
call complains about authentication.

> **Keep this session clear of the Hermes service-account token.** `hermes-host.yml`'s
> `agent` tag authenticates as a service account scoped to the `Hermes` vault alone, and
> `OP_SERVICE_ACCOUNT_TOKEN` overrides your own session for as long as it is set. A
> `main.yml` run from that shell cannot read `homelab` or `homelab-private`, so every SSH
> key lookup in `add_ssh_keys.yml` fails — and those lookups are `no_log`, so the error is
> censored and unhelpful. Run the agent stage in a subshell instead (see
> [Hermes Agent Host](#hermes-agent-host-mac-mini)), and confirm `env | grep '^OP_'` is
> empty before running `main.yml`.

**5. The two secrets, from 1Password:**

```bash
umask 077; op read "op://homelab-private/Default Ansible Vault password/password" > ~/.ansible-vault-pass
op read "op://homelab/fordlab/private key" --out-file ~/.ssh/fordlab.pem && chmod 600 ~/.ssh/fordlab.pem
```

`fordlab` lives in the shared `homelab` vault; everything else is in `homelab-private`.

**6. Make the vault password discoverable.** Without this, any run touching `config_work.yml`
fails to decrypt. Do not put the path in `ansible.cfg` — a missing file there breaks *every*
run, including ones with nothing encrypted:

```bash
echo 'export ANSIBLE_VAULT_PASSWORD_FILE="$HOME/.ansible-vault-pass"' >> ~/.bashrc && source ~/.bashrc
```

**7. Dependencies:**

```bash
python -m venv .venv && source .venv/bin/activate
pip install --upgrade pip && pip install ansible-core==2.21.3 ansible-lint yamllint
ansible-galaxy install -r requirements.yml
```

**8. Acceptance test.** `drift.yml` is read-only and exercises SSH, the inventory, the profile
assert and vault decryption in one pass:

```bash
ansible-playbook drift.yml --limit personal_macs
cp config_work.yml config.yml && ansible-playbook drift.yml --limit work_mac
```

Zero across every bucket on both means the control node is fully migrated. The work run is
the one that proves the vault password works, since it is the only profile with an encrypted
value.

---

## Use with a Remote Mac

You can use this playbook to manage other Macs—local or remote (e.g., MacStadium). Ensure SSH access is enabled on the target Mac:

1. System Settings → General → Sharing
2. Enable **Remote Login**

Or via command line:

```bash
sudo systemsetup -setremotelogin on
```

Add the host to the `inventory` file under the appropriate group:

```ini
[macbook]
192.0.2.10  ansible_user=mford ansible_ssh_private_key_file=~/.ssh/fordlab.pem ansible_python_interpreter=/opt/homebrew/bin/python3

[personal_macs:children]
macbook
macmini
```

The address above is a documentation placeholder (RFC 5737) -- substitute the Mac's real
one. Real addresses belong in `inventory`, which is gitignored, because this repo is
public. The play targets `personal_macs:work_mac`, so a host outside those groups is
never picked up. If SSH keys are not used, add `--ask-pass` when running
`ansible-playbook`.

---

## Running a Specific Set of Tagged Tasks

Run only selected portions of the playbook using tags:

```bash
ansible-playbook main.yml --limit macbook -K --tags "dotfiles,homebrew"
```

Available tags: `homebrew`, `dotfiles`, `mas`, `dock`, `cleanmac`, `sudoers`, `terminal`,
`osx`, `sublime-text`, `extra-packages`, `post`.

Selecting with `--tags` is safer than excluding with `--skip-tags`, because an unselected
task is filtered out before its loops and conditions are ever evaluated.

The Dock role also exposes `dock-add`, `dock-remove`, `dock-move`, `dock-validate`, and
`dock-install`. `--tags dock-add` is the **non-destructive** option: it validates and adds
items, but never reaches the `dockutil --remove all` task, which is tagged `dock-remove`.
Use it on any machine whose existing Dock you want to keep.

---

## Config Profiles

`default.config.yml` holds defaults. The active configuration is `config.yml`, which is
**required** and gitignored. Two profiles are kept in the repo and copied over it:

| Profile | Machines | Intent |
| --- | --- | --- |
| `config_personal.yml` | M1 MacBook Pro, Mac mini | Stateless — rebuilt from scratch, enforcement wanted |
| `config_work.yml` | M4 work MacBook Pro | Never reformatted — watch for drift |

```bash
cp config_personal.yml config.yml
```

> **Re-copy after every edit.** `config.yml` is a snapshot, not a live view. If you change
> a profile file and forget to copy it again, the play runs against the old contents with no
> warning — the `config_profile` assert catches the *wrong* profile, not a *stale* one.
>
> Do not make `config.yml` a symlink to work around this: `cp` follows symlinks, so
> `cp config_work.yml config.yml` would then overwrite `config_personal.yml` in place.

Each declares `config_profile:` (`personal` or `work`). `main.yml` asserts that it matches
the target's inventory group and aborts on the first task if it doesn't, so a mis-copied
profile can't silently provision the wrong machine.

Host-specific packages layer on top of the shared lists, keyed by inventory group:
`homebrew_macbook_packages`, `homebrew_macmini_cask_apps`, and so on.

App Store apps follow the same pattern with `mas_macbook_apps` (Office, VMware Remote
Console). These are installed by their own task in `main.yml` rather than by the
`geerlingguy.mac.mas` role, and without `become`, so `mas` talks to the signed-in App
Store session instead of running as root.

Dotfiles are installed by default. Disable with:

```yaml
configure_dotfiles: no
```

### Third-party Homebrew taps

Homebrew silently **ignores** untrusted taps — `brew install terraform` quietly falls back
to the older homebrew-core formula instead of failing. Declare both the tap and the
formulae to trust:

```yaml
homebrew_taps:
  - hashicorp/tap

homebrew_trusted_formulae:
  - hashicorp/tap/packer
  - hashicorp/tap/terraform
```

`tasks/homebrew-trust.yml` applies these in `pre_tasks`, before the Homebrew role installs
anything. It cannot run under `--check` (trusting a tap is a state change), so run it once
by hand on a new machine if you want dry runs to be meaningful.

---

## Checking for Drift

`drift.yml` is read-only — it installs, upgrades, and removes nothing:

```bash
ansible-playbook drift.yml --limit personal_macs
```

It reports what `config.yml` declares against what is actually installed, in three buckets
per category (Homebrew formulae, casks, Mac App Store): *declared but not installed*,
*installed but not declared* — with a paste-ready YAML block — and *declared for removal but
still present*. It also lists Mac App Store apps with updates available, via
`mas outdated`.

Reports are written to `drift-reports/<host>.md`, which is gitignored.

Note that `mas_upgrade_all_apps` is `false` in every profile on purpose: the
`geerlingguy.mac.mas` role runs `mas upgrade` under `become`, so it drives the App
Store as root rather than in your signed-in session, and `community.general.mas` has
no timeout — a stalled upgrade hangs the play with no output. `drift.yml` surfaces
the pending updates instead; apply them from the App Store app.

---

## Hermes Agent Host (Mac mini)

`hermes-host.yml` is a separate playbook that turns the Mac mini into an always-on host
for the Hermes AI agent: a dedicated non-admin `hermes` account, Ollama, a Podman sandbox
and the Hermes gateway, all as LaunchDaemons, with secrets pulled from 1Password at run
time. It targets the `macmini` group and does not use `config.yml`; its settings are in
`hermes.config.yml`.

Only the `agent` tag needs the 1Password service-account token. Run it in a subshell, so
the token never exists in the shell you work in:

```bash
( read -rsp "Paste token, then Enter: " OP_SERVICE_ACCOUNT_TOKEN; echo; export OP_SERVICE_ACCOUNT_TOKEN
  ansible-playbook hermes-host.yml --tags agent --diff )
```

A full run includes the `agent` tag, so give it the same subshell without
`--tags agent`. Every other tag needs no token:

```bash
ansible-playbook hermes-host.yml --tags power,user,packages
```

**Do not export that token in a shell you then run `main.yml` from.** It overrides your
own `op` session, and the service account can read only the `Hermes` vault — so the SSH
key lookups, which need `homelab` and `homelab-private`, all fail. A subshell makes that
impossible by construction; `export` plus `unset` does not, because an interrupted run
never reaches the `unset`.

Prerequisites, first-run order and troubleshooting: [hermes-host.md](hermes-host.md)

---

## Full / From-Scratch Setup Guide

A complete from-scratch macOS setup guide is available here:

[full-mac-setup-mford.md](full-mac-setup-mford.md)

---

## Testing the Playbook

This project is [continuously tested on GitHub Actions' macOS infrastructure](https://github.com/michaelford85/mac-dev-playbook/actions?query=workflow%3ACI).


You can also run macOS itself inside a VM, for at least some of the required testing (App Store apps and some proprietary software might not install properly). I currently recommend:

  - [UTM](https://mac.getutm.app)
  - [Tart](https://github.com/cirruslabs/tart)

## Learn Ansible

Check out [Master Ansible](https://teachmeansible.com/), which teaches you how to automate almost anything with Ansible.


---

## Author

This project was originally created by [Jeff Geerling](https://www.jeffgeerling.com/) (with inspiration from [MWGriffin/ansible-playbooks](https://github.com/MWGriffin/ansible-playbooks)).

[badge-gh-actions]: https://github.com/michaelford85/mac-dev-playbook/actions/workflows/ci.yml/badge.svg?branch=master
[link-gh-actions]:  https://github.com/michaelford85/mac-dev-playbook/actions/workflows/ci.yml


