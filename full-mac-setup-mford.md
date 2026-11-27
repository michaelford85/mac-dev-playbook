# Full Mac Setup Process (for Michael Ford)

There are some things in life that just can't be automated... or aren't 100% worth the time :(

This document covers that, at least in terms of setting up a brand new Mac out of the box.

**Scope:** this is the from-scratch rebuild runbook for the *personal* machines (M1 MacBook
Pro, Mac mini). The work Mac is never reformatted — see [Work Mac](#work-mac) at the end.

Two machines are involved throughout, and it matters which one you are typing on:

- **Control machine** — the Linux box that has Ansible and this repo. Everything
  `ansible-*` runs here.
- **Target Mac** — the machine being built. Everything `brew`, `defaults`, and GUI runs here.

The default location for all necessary files in Dropbox is:
- In the Dropbox GUI: `/Dropbox/My Documents/Macbook Ansible Restore`
- On the target Mac: `{{ dropbox_local_path }}/My Documents/Macbook Ansible Restore`
  - Where `{{ dropbox_local_path }}` is the path to the Dropbox folder on the target machine, that you should also specify in the `config.yml` file.

## Picking a config profile

The repo ships two profile files. Neither is used directly — **copy the one you want over
`config.yml`**, which is gitignored and is the only file the playbook reads:

```bash
cp config_personal.yml config.yml   # M1 MacBook Pro, Mac mini
cp config_work.yml     config.yml   # M4 work MacBook Pro
```

`config.yml` is a **snapshot**. Edit a profile and you must copy it over again — otherwise
the play runs against the old contents silently. The `config_profile` assert catches the
wrong profile, not a stale one.

Do not reach for a symlink here: `cp` follows symlinks, so once `config.yml` points at a
profile, `cp config_work.yml config.yml` overwrites `config_personal.yml` in place rather
than repointing the link.

Each profile declares `config_profile:` (`personal` or `work`). `main.yml` asserts that this
matches the target's inventory group and aborts on the first task if it doesn't, so a
mis-copied config can no longer silently provision the wrong machine. A **missing**
`config.yml` is also a hard failure rather than a silent fall back to `default.config.yml`.

Inventory groups: `macbook`, `macmini` (both children of `personal_macs`), and `work_mac`.
Always pass `--limit`.

## Initial configuration of a brand new Mac

### Pre-automation Tasks — on the target Mac

Before starting, I completed Apple's mandatory macOS setup wizard (creating a local user account, and optionally signing into my iCloud account). Once on the macOS desktop, I do the following (in order):

  - SSH setup.
    - Manually copy the private SSH key that is needed to log into the remote Ansible machine. It is the `private key` field of the `fordlab` item in the **`homelab`** 1Password vault — save it to `~/.ssh/fordlab.pem` and `chmod 600` it. On a fresh Mac that means copying it out of the 1Password app or web GUI; once `op` exists, `op read "op://homelab/fordlab/private key" --out-file ~/.ssh/fordlab.pem` does it.
  - Turn on [Remote Login](https://support.apple.com/guide/mac-help/allow-a-remote-computer-to-access-your-mac-mchlp1066/mac) and [Screen Sharing](https://support.apple.com/guide/mac-help/turn-screen-sharing-on-or-off-mh11848/mac) in Settings on Target Mac
  - Ensure that the appropriate SSH Public key (the `public key` field of that same `fordlab` item) that allows remote access is populated in `~/.ssh/authorized_keys` on the target Mac.
  - Sign into:
    - iCloud
    - iMessage
    - Mac App Store
  - Ensure Apple's command line tools are installed (`xcode-select --install` to launch the installer)
    - The `elliotweiser.osx-command-line-tools` role does this too, but `git` is needed
      before the Homebrew role can clone anything, so do it by hand first.
  - Install homebrew:
    - `$ /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"`
    - Same reasoning: the playbook can install Homebrew, but several roles assume `brew`
      already exists on the `PATH`.

### Pre-automation Tasks — on the control machine

  - Install the ansible collections and roles required:
    - `$ ansible-galaxy install -r <repository root>/requirements.yml`
  - Put `config.yml` and `inventory` in place. Both are gitignored; copies live in Dropbox at
    `/Dropbox/My Documents/Macbook Ansible Restore/mac-dev-playbook_config_file`.
    - `config.yml` is a copy of `config_personal.yml` — see [Picking a config profile](#picking-a-config-profile).
    - Confirm the target's IP in `inventory` matches reality; these are DHCP addresses and have moved before.
  - Specify the privilege escalation password for your target machines. You have several options:
    - Make the playbook query you for the become password when running the main.yml file, with the argument `--ask-become-pass`
    - Specify the `ansible_become_password` variable in the `config.yml` file.
    - If you are running the playbook on multiple macs, and they have different passwords, you can set the inventory variable `ansible_become_pass`.

### Automated Installations

Run everything from the control machine. `--limit` is not optional — without it you would
target every personal Mac at once.

- **First pass — Homebrew and sudoers.**
  - `$ ansible-playbook main.yml --limit macbook --tags "homebrew,sudoers"`
  - Selecting tags is safer than skipping them: anything not tagged is filtered out before
    its conditions are ever evaluated.
  - If there are errors, you may need to finish up other tasks like installing 'old-fashioned' apps first.

- **Trust the HashiCorp tap** (one-time, on the target Mac). Homebrew silently *ignores*
  untrusted third-party taps, so without this `packer` and `terraform` quietly fall back to
  the older homebrew-core formulae instead of failing:
  - `$ brew trust --formula hashicorp/tap/packer hashicorp/tap/terraform`
  - `tasks/homebrew-trust.yml` also does this, but it can't run under `--check`, so doing it
    by hand once makes dry runs meaningful.

- **Install old-fashioned apps** (on the target Mac). These are installed by hand, not by
  Homebrew. Several of them also appear in `homebrew_cask_uninstalled_apps` — that is
  deliberate, and removes the *cask* version so the manual install is the only copy:
  - [Insta360 Link](https://www.insta360.com/download/insta360-link)
  - [Google Chat](https://chat.google.com/download/) from within Brave Browser
  - [VMWare Fusion Player](https://customerconnect.vmware.com/en/evalcenter?p=fusion-player-personal-13) (dmg file and license are in DropBox)
  - [MakeMKV](https://www.makemkv.com/) (License Key is in 1Password)
  - [Logi Options Plus](https://www.logitech.com/en-us/software/logi-options-plus.html)
  - [Docker Desktop](https://www.docker.com/products/docker-desktop/) — must be installed *and* uninstalled manually

- **Set up Dropbox and sync the following folders** (on the target Mac). Do this before the
  `post` pass, which reads the SSH config and the app configs out of Dropbox. The SSH keys
  themselves no longer come from Dropbox — they are pulled from 1Password:
  - `{{ dropbox_local_path }}/apps/`
  - `{{ dropbox_local_path }}/My Documents/Macbook Ansible Restore/`

- **Second pass — dotfiles, App Store apps, and the Dock.**
  - `$ ansible-playbook main.yml --limit macbook --tags "dotfiles,mas,dock"`
  - NOTE: The Dock may not show updates after this; in order to show the changes, run the following command in the Mac Terminal:
    - `killall Dock`
    - This command will terminate the Dock process, and macOS will automatically restart it. Any changes applied to the Dock should be resolved after this command.
  - The Dock is rebuilt from scratch every run (`dock_dockitems_erase_all: true`), so anything
    added by hand and not listed in `dock_dockitems` is removed.

### Post Automation Manual Processes
- Finder Settings:
  - Use the Terminal to permanently set hidden files to show in Finder
    - `$ defaults write com.apple.Finder AppleShowAllFiles true`
    - `$ killall Finder`
  - Finder Favorites Sidebar
    - ![Finder Favorites](./images/finder_favorites.png)
    - Remove Recent
    - Add:
      - ~/.ssh
      - ~/git-workspace
      - ~/chatgpt-workspace
      - ~/.kube
      - ~/Library/Caches
  - In Finder settings, check the box `Show all filename extensions` and set `New Finder windows show` to the home folder.
    - ![Finder Settings](./images/finder_settings.png)
- System Settings
  - Wi-Fi
    - Set Wireless SSID and DNS Server to Pihole
  - Privacy & Security
    - Privacy
      - Screen Recording
        - Give the following apps permissions
          - Brave Browser
          - Google Chrome
          - Microsoft Teams
          - WebEx
          - zoom.us
  - Desktop & Dock
    - Show recent applications in dock: `disabled`
    - Hot Corners
      - Upper Left: `Notification Center`
      - Lower Left: `Lock Screen`
      - Upper Right: `-`
      - Lower Right: `Put Display to Sleep`
  - Touch ID & Password
    - Add Fingerprints for TouchID
    - Allow Apple Watch to Unlock Mac
  - Internet Accounts
    - Set up Google Account and sync contacts and calendar with Mac
  - Trackpad
    - Tap to Click: `Enabled`
    - Tap with one finger
    - App Exposé: `Swipe Down with Four Fingers`
  - Sound:
    - Sound Effects:
      - Play user interface sound effects: `Disabled`
  - Open at Login:
    - Open at Login:
      - AlDente.app (if a laptop)
      - Dropbox.app
      - Rectangle.app
    - Allow in the Background:
      - 1Password.app
      - AlDente
      - Docker.app
      - Dropbox
      - ExpressVPN
      - Logi Options+
      - Microsoft Office Licensing
      - Spotify.app
      - Wireguard.app
      - zoom.us.app
  - Notifications
    - Home
      - Play Sound for notification: `disable`
- Google Chrome/Brave Browser:
  - Install Google Chrome/Brave Browser extensions (list in DropBox)
  - Import Google Chrome/Brave Browser bookmarks from Dropbox
  - Set Brave Browser to default
  - Set Brave Browser default search engine to Google
- Configure Wireguard
  - retrieve peer files from Shared Google Drive folder "Wireguard Clients"
- Sign into Slack workspaces (list in DropBox)
- Apps to Authenticate with License Keys (list in DropBox):
  - ExpressVPN
  - DaisyDisk
  - Al Dente
  - makemkv
- Change Optical Drive Settings:
  - ![Blu Ray and DVD Settings](./images/dvd_blu_ray.png)
- Wallpaper
  - Located in `{{ dropbox_local_path }}/My Documents/Desktop Backgrounds`
- **Third pass — post-provision tasks.** Run last; these pull the four SSH keys from
  1Password and copy the SSH config and app configs out of Dropbox, so Dropbox must be fully
  synced first. The 1Password lookup runs on the *control node*, so that shell needs a live
  session — `eval "$(op signin)"` — before the run. The Macs never need the `op` CLI.
  - `$ ansible-playbook main.yml --limit macbook --tags "post"`

### Manual Application Configurations
- Instructions and images found in Dropbox at `{{ dropbox_local_path }}/My Documents/Macbook Ansible Restore/apps`
- Applications to configure:
  - Handbrake
  - MakeMKV
  - Windows App
  - Logi Options+
  - Slack
  - Chrome
  - Brave
  - Wireguard
  - Texty (pair with the Android phone)
  - Ente Auth (sign in and restore the vault)

### Macbook-specific manual configuration
- Instructions and images found in Dropbox at `{{ dropbox_local_path }}/My Documents/Macbook Ansible Restore/apps`
  - AlDente

### Other MacOS App Notes
- Found at this Markdown file: [Mac Application Setup Notes](./mac-app-notes-mford.md)

## Checking for drift

`drift.yml` is read-only — it installs, upgrades, and removes nothing. It reports what
`config.yml` declares versus what is actually installed, so you can decide what to change in
the profile file:

```bash
ansible-playbook drift.yml --limit personal_macs
```

Reports land in `drift-reports/<host>.md` (gitignored). Three buckets per category
(Homebrew formulae, casks, Mac App Store): *declared but not installed*, *installed but not
declared* (with a paste-ready YAML block), and *declared for removal but still present*.

It also lists **Mac App Store apps with updates available**, via `mas outdated`:

```
### Updates available — 3
- `1569813296` — 1Password for Safari (8.12.2 -> 8.12.33)
```

Use it after any hand-installed app, and before a rebuild, to make sure the profile still
describes the machine.

### App Store updates are applied by hand

`mas_upgrade_all_apps` is `false` in every profile, deliberately. The
`geerlingguy.mac.mas` role runs `mas upgrade` under `become`, so it drives the App Store as
**root** rather than in your signed-in session — upgrades never show as in progress — and
`community.general.mas` has no timeout, so a stalled upgrade hangs the play with no output
and no failure.

So `drift.yml` reports the pending updates and you apply them from the App Store app. Check
what is waiting without running the playbook at all:

```bash
mas outdated
```

## Work Mac

The M4 is never reformatted; the goal there is drift detection, not enforcement.
`config_work.yml` is set up accordingly:

| Setting | Value | Why |
| --- | --- | --- |
| `homebrew_upgrade_all_packages` | `false` | No mass upgrades on a machine you only watch |
| `mas_upgrade_all_apps` | `false` | `mas upgrade` runs as root and can hang the play; see [App Store updates](#app-store-updates-are-applied-by-hand). False in *both* profiles |
| `dock_dockitems_erase_all` | `false` | `dockutil --remove all` would wipe a Dock that IT and daily use also shape |
| `configure_sudoers` | `false` | The rule is already macOS's default; passwordless sudo is **not** wanted here |
| `configure_cleanmac` | `false` | Never run the destructive cleanup on this machine |

Its package lists were baselined from `drift.yml` on 2026-08-23, so the profile is a record
of what is on the machine rather than a rebuild recipe. Start with the read-only report:

```bash
cp config_work.yml config.yml
ansible-playbook drift.yml --limit work_mac
```

If you do want to touch the Dock there, `--tags dock-add` validates and adds items without
ever running `dockutil --remove all` (that task is tagged `dock-remove`), so the existing
Dock survives:

```bash
ansible-playbook main.yml --limit work_mac --tags dock-add
```

## When formatting old Mac
  - [Apple: What to do before you sell, give away, or trade in your Mac](https://support.apple.com/en-us/102437)
  - Sign out of iCloud, iMessage, and the App Store, then Erase All Content and Settings.

## Todo list for post provision automation
- Apps to Configure
  - Alcove
