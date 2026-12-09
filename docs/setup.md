# Setup

## 1. Install

> **Not on PyPI yet.** Until the first PyPI release, install from GitHub instead:
> `uv tool install git+https://github.com/sp1thas/veilkeep` (or the same URL with `pipx install`).
> Avoid `uvx` for now: `connect` registers `uvx --from veilkeep …`, which needs the PyPI package.

```bash
uv tool install veilkeep
```

This puts `veilkeep`, `veilkeep-mcp` and `veilkeep-work-mcp` on your PATH (usually
`~/.local/bin`). `pipx install veilkeep` works the same way, and `uvx veilkeep …` runs it
without installing. Upgrade with `uv tool upgrade veilkeep`.

Working on Veilkeep itself? Clone the repo and run `just setup` (or `uv sync`): it installs
in editable mode and turns on a git hook that blocks commits containing real names from
your vault. `just` is optional; every recipe is a plain `uv` command.

## 2. Choose folders

Two folders, both **outside any git repository** and not inside each other:

| Folder | Holds |
|---|---|
| data | `core.md` (your overview) and `topics/*.md` |
| vault | `tokens.yaml`: the real values behind placeholders, **in plaintext** |

```bash
veilkeep init
```

`init` asks for both folders. Press Enter to accept the defaults, `~/veilkeep/data` and
`~/veilkeep/vault`; one local folder is all you need to start. To choose other folders
without being asked, pass them:

```bash
veilkeep init --data-dir ~/somewhere/data --vault-dir ~/somewhere/vault
```

Without a terminal (a script, CI), or with `--yes` / `-y`, `init` uses the defaults
without asking. Once folders are configured, re-running `init` uses them and asks nothing.
The same checks apply to typed answers: both folders outside any git repository and
neither inside the other; nothing is saved if a check fails.

This saves the paths to `~/.config/veilkeep/config.toml` and creates the files: `core.md`,
one file per topic template, and an empty vault readable only by you. It never overwrites
anything. `--topics finance,family` limits which templates are created.

### Syncing to other devices (optional)

Veilkeep works fine with a single local folder; nothing needs to sync. To use it on more
than one device, sync both folders with a tool you trust. Syncthing works well (it is
peer-to-peer, so no cloud holds your plaintext vault). Two ways to share them:
- **Recommended:** `data` and `vault` as two Syncthing folders, so the vault can go to
  fewer devices.
- **Simpler:** the parent folder (`~/veilkeep`) as one Syncthing folder.

Also:
- Add NAS or server devices as **untrusted (encrypted)** so they only store ciphertext.
- File versioning is your undo for anything an app saved. Keep it on for `data`. For the
  vault, keep versions only on trusted devices (they're plaintext).
- `init` adds a `.stignore` (skips temp files and `.DS_Store`) and
  `.metadata_never_index` (keeps Spotlight out) to both folders.
- Veilkeep makes topic files, the vault and their folders owner-only (`600` files, `700`
  folders). Syncthing carries these permission bits to your other devices, so the copies there
  are owner-only too. That is intended. Syncthing has a per-folder **Ignore Permissions**
  option (Advanced tab); leave it off, which is the default, so the permissions sync. If a
  device already holds looser copies, run `veilkeep check --fix` there.

## 3. Connect apps

```bash
veilkeep connect claude-code
```

```bash
veilkeep connect claude-desktop
```

```bash
veilkeep connect cursor --work
```

```bash
veilkeep connect codex --work
```

Or connect every app installed on this device in one go (apps whose config folder doesn't
exist are skipped and listed):

```bash
veilkeep connect --all
```

Each app's config file, with a `.bak` copy of the previous version kept next to it:

| App | Key | macOS | Linux | Windows |
|---|---|---|---|---|
| `claude-code` | | Runs `claude mcp add veilkeep -s user …` | same | same |
| `claude-desktop` | `mcpServers` | `~/Library/Application Support/Claude/claude_desktop_config.json` | `~/.config/Claude/claude_desktop_config.json` | `%APPDATA%\Claude\claude_desktop_config.json` |
| `cursor` | `mcpServers` | `~/.cursor/mcp.json` | same | `%USERPROFILE%\.cursor\mcp.json` |
| `windsurf` | `mcpServers` | `~/.codeium/windsurf/mcp_config.json` | same | `%USERPROFILE%\.codeium\windsurf\mcp_config.json` |
| `gemini` (Gemini CLI) | `mcpServers` | `~/.gemini/settings.json` | same | `%USERPROFILE%\.gemini\settings.json` |
| `vscode` | `servers` | `~/Library/Application Support/Code/User/mcp.json` | `~/.config/Code/User/mcp.json` | `%APPDATA%\Code\User\mcp.json` |
| `zed` | `context_servers` | `~/.config/zed/settings.json` | `~/.config/zed/settings.json` | `%APPDATA%\Zed\settings.json` |
| `codex` | `[mcp_servers.veilkeep]` | `~/.codex/config.toml` (or `$CODEX_HOME`) | same | `%USERPROFILE%\.codex\config.toml` |

On Linux, `$XDG_CONFIG_HOME` replaces `~/.config`. Only Veilkeep's own entry is added or
replaced; other servers and settings are kept. VS Code and Zed allow comments in these
files: `connect` reads them, but writes plain JSON, so the comments end up only in the
`.bak` copy (it says so when that happens). A file that isn't valid JSON is left alone.

Add `--dry-run` to see the change first. Run `connect` again to switch an app between
personal and work mode.

To undo it, `veilkeep disconnect <app>` (or `--all`) removes Veilkeep's entry, and the
pre-rename `persona` entry, from the app's config; other servers and settings are kept and
the previous file is saved as `.bak`. For Claude Code it runs `claude mcp remove`.

What `connect` registers depends on how Veilkeep is installed:

| Install | Registered command |
|---|---|
| `just setup`, `uv tool install veilkeep`, `pipx`, a virtualenv | The absolute path of `veilkeep-mcp` (or `veilkeep-work-mcp`), so GUI apps that don't see your shell `PATH` can start it |
| `uvx veilkeep connect …` (a throwaway environment in uv's cache) | `uvx --from veilkeep veilkeep-mcp` (or `veilkeep-work-mcp`), with the absolute path of `uvx`. The cache path itself would break when the cache is cleaned; uvx rebuilds it on demand instead |

Restart the app afterwards (Claude Code picks it up in the next session). Apps receive the usage rules from the server
itself, so there are no instruction files to install.

**Any other MCP app:** register a stdio server with the command from
`command -v veilkeep-mcp` (or `command -v veilkeep-work-mcp`, with no arguments, for a work tool).

**claude.ai in the browser or on mobile** can't start local servers, so Veilkeep doesn't
work there.

## 4. Fill it in

Start a chat in a connected personal app and pick the **interview** prompt from its prompt
or slash-command menu (in Claude Code: `/mcp__veilkeep__interview`, optionally with a topic
such as `family`). Apps without prompt support work just as well if you say:

> Interview me to fill in my persona. A few questions at a time, one topic at a time.

The app asks questions topic by topic and saves your answers with `remember`; real names go
to the vault behind placeholders. A work app's interview covers public topics only.

Or just mention things as they come up: "remember that…".

## 5. Private and public topics

Each topic file can start with front-matter:

```markdown
---
description: Household money. Income, fixed costs, savings goals.
private: true
---
```

`private: true` hides the topic from apps connected with `--work`. Topics an app creates
are private by default in personal apps, and public when a work app creates them. Change
the flag in any editor.

## 6. Protect the vault

On every device that syncs the vault:

- [ ] full-disk encryption is on (FileVault, LUKS, BitLocker)
- [ ] macOS and Linux: the vault folder is `700` and `tokens.yaml` is `600` (`init` sets
      this, `check` reports changes)
- [ ] Windows: the vault is under your user profile (`check` warns otherwise); Veilkeep
      can't set permissions there, see [security](security.md#windows)
- [ ] it's not inside iCloud Drive, OneDrive, Dropbox or another cloud folder
- [ ] backups containing it are encrypted

Optional: encrypt the vault on disk (next section).

Optional: stop Claude Code from opening the vault with its Read tool. Add this to
`~/.claude/settings.json`, using your vault path:

```json
{ "permissions": { "deny": ["Read(~/veilkeep/vault/**)"] } }
```

### Encrypting the vault (optional)

Off by default. With it on, the vault is stored as `tokens.yaml.age`, an
[age](https://age-encryption.org) file, and its key (an age identity) is kept in the OS keychain:
macOS Keychain, Windows Credential Manager, or the Secret Service (GNOME Keyring, KWallet) on
Linux. See [security](security.md#vault-encryption-optional) for what this does and doesn't protect.

1. Install the optional extra: `uv tool install 'veilkeep[encrypt]'` (or
   `pipx install 'veilkeep[encrypt]'`; in a clone, `uv sync --extra encrypt`).
2. Run `veilkeep init --encrypt-vault`. It creates a key, stores it in the keychain, writes
   `tokens.yaml.age`, checks that it reads back identically and deletes `tokens.yaml`.
3. **The key is printed once.** Save it in a password manager. It's what other devices need, and
   the only way back in if this device's keychain is lost. Anyone holding the key and a copy of
   the vault can read it.

Everything else (the MCP tools, `check`, `migrate`, the commit guard) works as before.
`veilkeep doctor` shows whether encryption is on and whether this device can open the vault.

- **Another device**: the encrypted vault arrives through sync, but the keychain doesn't. Install
  the extra, put the key in a file (one line, `AGE-SECRET-KEY-1…`; a file made by `age-keygen`
  works too), run `veilkeep init --encrypt-vault --identity-file FILE`, then delete the file.
  Veilkeep checks that the key opens the vault before storing it.
- **Lost the printed key?** Read it back from the keychain on a device that has it: the entry has
  service `veilkeep` and account `vault-identity:<absolute vault folder>` (`doctor` prints both).
  On macOS: `security find-generic-password -s veilkeep -a 'vault-identity:/path/to/vault' -w`;
  on Linux: `secret-tool lookup service veilkeep username 'vault-identity:/path/to/vault'`; on
  Windows: Credential Manager, or `python -c "import keyring; print(keyring.get_password('veilkeep', 'vault-identity:C:\\path\\to\\vault'))"`.
  The account name holds the folder path, so a device whose vault lives elsewhere has its own entry.
- **Turning it off**: `veilkeep init --decrypt-vault` writes `tokens.yaml` back and removes
  `tokens.yaml.age`. The key stays in the keychain, since older encrypted copies still need it.
- **Editing a value by hand**: turn encryption off, edit `tokens.yaml`, turn it on again.
- Deleting `tokens.yaml` doesn't erase older plaintext copies: Syncthing versions
  (`.stversions`), backups and other devices' sync history may still hold them. Remove those too.
- The commit guard needs the extra to check against an encrypted vault; the repo's hook runs
  with `--all-extras`. Without it the guard fails closed with an install hint.

## Another device

1. Share the folders to it (for example in Syncthing).
2. Install it there: `uv tool install veilkeep`.
3. Run `veilkeep init` and give this device's paths (or accept the defaults if the folders
   arrive at `~/veilkeep/data` and `~/veilkeep/vault`). If the vault is encrypted, install
   `veilkeep[encrypt]` and add `--encrypt-vault --identity-file FILE` (see above).
4. Run `veilkeep connect` for each app.

## Troubleshooting

Start with `veilkeep doctor`. It checks the server binaries apps start, your folders and
their data format, file permissions, and whether each installed app has Veilkeep registered
with a command that still exists. Every failed check prints the command that fixes it, and
it changes nothing itself.

| Problem | Fix |
|---|---|
| `doctor`: `registered command not found` | Veilkeep moved or was reinstalled elsewhere: run `veilkeep connect <app>` again |
| `No data dir configured` | Run `veilkeep init` |
| `… is inside a git repository` | Move the folder out; personal data must never be committed |
| An app doesn't show Veilkeep | Restart the app. Then check its MCP log: Claude Desktop writes `~/Library/Logs/Claude/mcp-server-veilkeep.log` |
| `--client is no longer supported` in an app's log | The app still has the old setup: run `veilkeep connect <app>` again |
| A topic reads as "no topic" in one app but exists | That app is in work mode and the topic is `private: true`. Remove `private: true`, or reconnect the app without `--work` |
| `check` lists `sync-conflict` files | Syncthing saw the same file changed on two devices. Merge the copy into the original, then delete it |
| Old-format files found, or `uses the older data format` | Run `veilkeep migrate` |
| `check`: `… can be read by other users`, or `doctor`: `data permissions` | Files from before owner-only permissions: run `veilkeep check --fix` |
| `the vault is encrypted, but age support is not installed` | Install the extra: `uv tool install 'veilkeep[encrypt]'` |
| `this device's keychain has no key for it` | Import the key: `veilkeep init --encrypt-vault --identity-file FILE` |
| `uses data format N, but this version of veilkeep only understands formats up to …` | Another device runs a newer Veilkeep: upgrade this one (`uv tool upgrade veilkeep`) |
