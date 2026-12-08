# Setup

## 1. Install

```bash
cd veilkeep && just setup
```

This installs `veilkeep` and `veilkeep-mcp` on your PATH (usually `~/.local/bin`) in
editable mode, so pulling new code takes effect immediately. It also turns on a git hook
that blocks commits containing real names from your vault.

## 2. Choose folders

Two folders, both **outside any git repository** and not inside each other:

| Folder | Holds |
|---|---|
| data | `core.md` (your overview) and `topics/*.md` |
| vault | `tokens.yaml`: the real values behind placeholders, **in plaintext** |

```bash
veilkeep init --data-dir ~/sync/veilkeep/data --vault-dir ~/sync/veilkeep/vault
```

This saves the paths to `~/.config/veilkeep/config.toml` and creates the files: `core.md`,
one file per topic template, and an empty vault readable only by you. It never overwrites
anything. `--topics finance,family` limits which templates are created.

### Syncthing

Share the folders in Syncthing. Two ways:
- **Recommended:** `data` and `vault` as two Syncthing folders, so the vault can go to
  fewer devices.
- **Simpler:** the parent folder (`~/sync/veilkeep`) as one Syncthing folder.

Also:
- Add NAS or server devices as **untrusted (encrypted)** so they only store ciphertext.
- File versioning is your undo for anything an app saved. Keep it on for `data`. For the
  vault, keep versions only on trusted devices (they're plaintext).
- `init` adds a `.stignore` (skips temp files and `.DS_Store`) and
  `.metadata_never_index` (keeps Spotlight out) to both folders.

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

| App | What `connect` changes |
|---|---|
| `claude-code` | Runs `claude mcp add veilkeep -s user …` |
| `claude-desktop` | `~/Library/Application Support/Claude/claude_desktop_config.json` (backup: `.bak`) |
| `cursor` | `~/.cursor/mcp.json` (backup: `.bak`) |
| `codex` | `~/.codex/config.toml` (backup: `.bak`) |

Add `--dry-run` to see the change first. Run `connect` again to switch an app between
personal and work mode.

What `connect` registers depends on how Veilkeep is installed:

| Install | Registered command |
|---|---|
| `just setup`, `uv tool install veilkeep`, `pipx`, a virtualenv | The absolute path of `veilkeep-mcp` (or `veilkeep-work-mcp`), so GUI apps that don't see your shell `PATH` can start it |
| `uvx veilkeep connect …` (a throwaway environment in uv's cache) | `uvx --from veilkeep veilkeep-mcp` (or `veilkeep-work-mcp`), with the absolute path of `uvx`. The cache path itself would break when the cache is cleaned; uvx rebuilds it on demand instead |

Restart Claude Desktop or Cursor afterwards. Apps receive the usage rules from the server
itself, so there are no instruction files to install.

**Any other MCP app:** register a stdio server with the command from
`command -v veilkeep-mcp` (or `command -v veilkeep-work-mcp`, with no arguments, for a work tool).

**claude.ai in the browser or on mobile** can't start local servers, so Veilkeep doesn't
work there.

## 4. Fill it in

Start a chat in a connected personal app and say:

> Interview me to fill in my persona. A few questions at a time, one topic at a time.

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

- [ ] FileVault (full-disk encryption) is on
- [ ] the vault folder is `700` and `tokens.yaml` is `600` (`init` sets this, `check`
      reports changes)
- [ ] it's not inside iCloud Drive, Dropbox or another cloud folder
- [ ] backups containing it are encrypted

Optional: stop Claude Code from opening the vault with its Read tool. Add this to
`~/.claude/settings.json`, using your vault path:

```json
{ "permissions": { "deny": ["Read(~/sync/veilkeep/vault/**)"] } }
```

## Another device

1. Share the folders to it in Syncthing.
2. Clone the repo and run `just setup`.
3. Run `veilkeep init --data-dir … --vault-dir …` with this device's paths.
4. Run `veilkeep connect` for each app.

## Troubleshooting

| Problem | Fix |
|---|---|
| `No data dir configured` | Run `veilkeep init --data-dir … --vault-dir …` |
| `… is inside a git repository` | Move the folder out; personal data must never be committed |
| An app doesn't show Veilkeep | Restart the app. Then check its MCP log: Claude Desktop writes `~/Library/Logs/Claude/mcp-server-veilkeep.log` |
| `--client is no longer supported` in an app's log | The app still has the old setup: run `veilkeep connect <app>` again |
| A topic reads as "no topic" in one app but exists | That app is in work mode and the topic is `private: true`. Remove `private: true`, or reconnect the app without `--work` |
| `check` lists `sync-conflict` files | Syncthing saw the same file changed on two devices. Merge the copy into the original, then delete it |
| Old-format files found, or `uses the older data format` | Run `veilkeep migrate` |
| `uses data format N, but this version of veilkeep only understands formats up to …` | Another device runs a newer Veilkeep: upgrade this one (`uv tool upgrade veilkeep`) |
