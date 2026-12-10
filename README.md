# Dotfiles

`bin/manage_df` uses GNU Stow to install the packages listed in `profiles/`. Keep the checkout at a stable path because Stow links point into it. The profile record lives in `~/.config/manage_df/profile.json` and stores the checkout path and last successful package selection.

| Profile | Packages | Check on the machine |
| --- | --- | --- |
| `arch-wsl` | Git, Fish, agents, Codex, LazyGit and `bin` | Keep the checkout and home inside the distro. Check a fresh Fish session, the Git include origin and the Codex hook output. |
| `macos` | Git, Fish, AeroSpace, agents, Claude and Codex | Reload AeroSpace and try its workspace bindings. Check both Claude links and start a Codex session to verify the hook. |
| `arch-homelab` | Git, Fish, Arch admin and `bin` | Check the operator's shell and tools. Run the qBittorrent hook under the service account or in the container. |

## Layout

- `packages/` contains app packages that Stow targets at `~`, including `agents`, `claude` and `codex`.
- `bin/` holds the Python scripts and their helpers. Selecting `bin` links them into `~/.local/bin`.
- `homelab/save_source` runs under the qBittorrent service account or in its container.
- `inventory/` holds per-machine snapshots. `manual/` holds the uBlock rules for manual import.
- `archive/arch-desktop/` holds the retired desktop's original Git settings, Hyprland settings and theme-dependent configs for apps such as Kitty, bat and btop.

Add optional apps such as `starship`, `yazi`, `opencode` or `zed` to the profile that uses them. Yazi's `g C` shortcut uses `DOTFILES_PATH`. The `lazygit` config uses delta, and Zed's Linux theme settings refer to Noctalia.

### AI packages

| Package | Installed files |
| --- | --- |
| `agents` | Shared skills under `~/.agents/skills`. Stow links each skill directory so Codex can discover it. Local skill directories can sit beside the managed links. |
| `codex` | `~/.codex/hooks.json`. Select `agents` with it so the session-start hook can read the shared `adhd-bro` skill. |
| `claude` | `~/.claude/skills` links to the shared skills directory in the checkout. `~/.claude/CLAUDE.md` points to the OpenCode instructions in the checkout. |
| `opencode` | `~/.config/opencode/AGENTS.md` for accounts that use OpenCode. |

Keep app credentials, session history and account-specific settings in the account's local app directories. Back up manually installed files that conflict with the preview before switching them to package links.

## Bootstrap

The Python scripts use Python 3.12 or later. On Arch, the package names are `git`, `stow`, `fish`, `python`, `python-rich`, `python-rich-argparse` and `python-prompt_toolkit`. On macOS, use GNU Stow and check that the system Python you run from the checkout has all three Python modules. Install packages separately from applying dotfiles.

```sh
python3 --version
python3 -c 'import rich, rich_argparse, prompt_toolkit'
stow --version
```

## Preview and apply

Run from the checkout. A preview can name any profile. Apply and delete require a matching platform. The manager simulates the full plan before applying it and stops at conflicts. Profile mode uses the repository's Stow rules so local `.stowrc` options cannot change the plan.

Both Arch profiles declare `platform = "arch"`. Choose the profile for the package set you want. Inside WSL, apply and delete require the checkout and home to be inside the distro.

```sh
bin/manage_df --profile arch-wsl --dry-run
bin/manage_df --profile arch-wsl
bin/manage_df --dry-run
```

After the first apply, the saved profile is the default. `--profile saved` also selects it explicitly. `--pick` limits the operation to the chosen packages in the profile. A later plain run applies the full manifest, so edit the profile for lasting changes to its package list.

If you installed an earlier version of the `agents` package, the preview lists any managed skill links it will upgrade. Apply the profile to switch them to directory links. A skill directory containing local files is reported as a conflict.

If apply fails after simulation, fix the reported error and retry the same command. The manager checks the existing links on retry.

### Bash

Add `"bash"` to the `packages` list in the profile where you want the Bash startup files. The package links `~/.bash_profile`, `~/.bashrc` and `~/.bash_logout`. Run `bin/manage_df --dry-run` to review any existing files at those paths before applying the profile. Keep a copy of any startup files you replace.

### Git include

All three profiles select `git` for the shared name, email, global ignore rules and default branch. Add this entry once to the user's existing Git configuration. Preserve the order of other include entries and put overrides after the shared include where needed.

```gitconfig
[include]
    path = ~/.config/git/shared.inc
```

```sh
git config --show-origin --get init.defaultBranch
git config --show-origin --get user.email
git config --show-origin --get core.excludesFile
```

These defaults come from `~/.config/git/shared.inc`. Edit `packages/git/.config/git/shared.ignore` to share an ignore rule across profiles.

On Arch, add `path = ~/.config/git/arch.inc` under the same local `[include]` section. This enables the delta pager and `zdiff3`. On macOS, use the shared include above. To opt into delta on a Mac, include `~/.config/git/delta.inc` from its local Git config. Set `merge.conflictStyle` there if you also want to set a conflict style for that Mac.

## Move one existing account at a time

macOS and the Arch homelab have manually managed settings. Start with the profile preview from the checkout you plan to keep.

1. Record the active shell, installed apps and existing files or links at the profile's targets.
2. Back up any settings the profile would replace outside the checkout. Review local edits and keep the ones you still need. Move the files or links you plan to replace out of the way.
3. Preview again, then apply and add the Git includes for that account.
4. Start a new login and restart the affected apps. Keep the backups through those checks.

### Verify the installed integrations

On macOS, check that `~/.claude/skills` resolves to the shared skills and `~/.claude/CLAUDE.md` resolves to the OpenCode instructions. If you keep a locally merged `hooks.json`, leave `codex` out of that account's profile.

For a profile that installs the Codex hook, open **Settings → Hooks** in the desktop app or run `/hooks` in the CLI. Review and trust the `SessionStart` hook from `~/.codex/hooks.json`, then start a new Codex session. You can also run the command below to compare the installed hook's stdout with the skill file.

```sh
python3 - <<'PY'
import json
import subprocess
from pathlib import Path

home = Path.home()
hooks = json.loads((home / '.codex/hooks.json').read_text())['hooks']
command = hooks['SessionStart'][0]['hooks'][0]['command']
expected = (home / '.agents/skills/adhd-bro/SKILL.md').read_bytes()
assert expected and subprocess.check_output(['sh', '-c', command]) == expected
PY
```

On the homelab, record the existing qBittorrent hook command, account, executable path and download path. Keep the old hook path in use until the replacement runs as that account or inside that container. Use a disposable download to verify that `homelab/save_source` writes a `.source` file where qBittorrent can see it.

## Update, switch and roll back

For an update, review the incoming changes and pull into a clean checkout. Editing through a Stow symlink changes the checkout. If an installed source or package will be removed or renamed, preview and unstow it using the old revision before pulling the move.

```sh
bin/manage_df --restow --dry-run
bin/manage_df --restow
```

To switch to another profile for the same platform, preview with its name and review the packages to add, retain and remove. Use the same sequence after editing a manifest. Replaced files and links pointing elsewhere are conflicts to review.

To roll back, preview and delete the profile, then remove the Git includes added during migration and restore the backed-up local files and links. For old Arch desktop links, use the original Stow layout at its former checkout path from revision `e7f3295`.

```sh
bin/manage_df --delete --dry-run
bin/manage_df --delete
```

Native Windows is a future task. The Windows machine's Git and Fish settings live in Arch WSL.

## Machine snapshots

Choose a stable ID for each machine or WSL instance, even when two machines use the same profile. Pass it with `--machine` or store it in `~/.config/manage_df/machine-id`.

```sh
bin/backup_system_state --machine arch-wsl-laptop
```

The snapshot lives under `inventory/arch-wsl-laptop/`. The script collects account groups, pacman lists where available, and enabled units for each reachable systemd manager. A working collector with no items writes an empty file. An unavailable collector reports its status and leaves its last output in place. A collection error leaves the whole previous snapshot in place. Review the files before committing them.

The original four lists are in `inventory/legacy/`. The manually maintained uBlock rules are in `manual/ublock-rules.txt`.
