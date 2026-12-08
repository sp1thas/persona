# Veilkeep

<!-- mcp-name: io.github.sp1thas/veilkeep -->

_Formerly "persona"._ The old `persona` commands and `PERSONA_*` variables still work for now; see the changelog.

One personal context for all your AI apps (Claude Code, Claude Desktop, Cursor, Codex,
and whatever comes next), kept as plain markdown in a folder you own, with real names
replaced by placeholders like `{{PARTNER}}`.

- **Just talk.** Apps read your persona when it helps, and save what you tell them
  ("remember that…") straight away.
- **No real names in the files.** Known names are swapped for placeholders automatically
  on every save. The real values live in a separate vault file and are only filled in on
  your machine, never sent back to a model.
- **Private topics stay private.** Topics marked `private` (finance, family, health)
  are hidden from apps you connect in work mode.
- **Your folder, your sync.** Plain files in one local folder you can edit in any editor.
  Syncing them to other devices (for example with Syncthing) is optional. This repo holds code only.

![Veilkeep in under a minute: a personal app reads a private topic, a work app can't see it, a real name is saved as a placeholder, and write_for_real fills placeholders on your machine (fake example data)](https://raw.githubusercontent.com/sp1thas/veilkeep/main/demo/veilkeep-demo.gif)

What each app, the files and the AI vendor actually see: [docs/what-the-vendor-sees.md](docs/what-the-vendor-sees.md).
Re-render or try the demo yourself: [demo/](demo/).

```text
  Claude Code ────┐                    ┌─ data/   core.md, topics/*.md          (local; sync optional)
  Claude Desktop ─┼── veilkeep-mcp ─────┤
  Cursor --work ──┘   (4 tools)        └─ vault/  tokens.yaml: {{X}} → real value (plaintext, or optionally encrypted)
```

## Setup (5 minutes)

Install with [uv](https://docs.astral.sh/uv/) (recommended):

> **Not on PyPI yet.** Until the first PyPI release, install from GitHub instead:
> `uv tool install git+https://github.com/sp1thas/veilkeep` (or the same URL with `pipx install`).
> Avoid `uvx` for now: `connect` registers `uvx --from veilkeep …`, which needs the PyPI package.


```bash
uv tool install veilkeep
```

Or run it without installing, or use pipx:

```bash
uvx veilkeep --help
```

```bash
pipx install veilkeep
```

```bash
veilkeep init
```

`init` asks where to keep your files; press Enter to accept `~/veilkeep/data` and
`~/veilkeep/vault`. Add `--yes` to skip the questions, or pass `--data-dir` and
`--vault-dir` to choose other folders.

Then connect your apps. Each command does the whole registration:

```bash
veilkeep connect claude-code
```

```bash
veilkeep connect claude-desktop
```

```bash
veilkeep connect cursor --work
```

Or `veilkeep connect --all` for every supported app installed here: Claude Code, Claude
Desktop, Cursor, Windsurf, Zed, VS Code, Gemini CLI and Codex, on macOS, Linux and Windows.
`--work` registers `veilkeep-work-mcp`, a separate server that never holds private topics or vault values. Restart the app after
connecting.

## Daily use

| You say | What happens |
|---|---|
| "What do you know about me?" | The app reads your overview |
| "Help me plan this month's budget" | It reads the `finance` topic |
| "Remember that my sister Maria moved to Lyon" | Saved as `{{SISTER}} moved to {{CITY_SISTER}}`; Maria and Lyon go to the vault; the app tells you what it saved |
| "Actually she moved to Paris" | The fact is corrected |
| "Write my sister a birthday message" | Written with `{{SISTER}}`; the real name is filled in on your machine and put in your clipboard |
| Pick the **interview** prompt (or say "Interview me to fill in my persona") | The app asks you questions topic by topic and saves each answer through `remember`, tokenised |

Review or tidy anything by opening the folder in any editor (Obsidian works well). Now
and then, run:

```bash
veilkeep check
```

It reports real names typed by hand (`veilkeep check --fix` replaces them),
sync conflicts (if you use Syncthing), and facts waiting in "To review" sections.

## Commands

| Command | What it does |
|---|---|
| `veilkeep init [-y] [--data-dir …] [--vault-dir …] [--topics a,b]` | Ask for (or default) folder paths, save them and create missing files. Safe to re-run |
| `veilkeep init --encrypt-vault [--identity-file F]` / `--decrypt-vault` | Optional: encrypt the vault with age, key in the OS keychain (needs `veilkeep[encrypt]`; see [setup](docs/setup.md#encrypting-the-vault-optional)) |
| `veilkeep connect <app>\|--all [--work] [--dry-run]` | Connect `claude-code`, `claude-desktop`, `cursor`, `windsurf`, `zed`, `vscode`, `gemini` or `codex`; `--all` connects every installed one |
| `veilkeep disconnect <app>\|--all [--dry-run]` | Remove Veilkeep's entry (and the pre-rename `persona` one) from an app; nothing else is touched and a `.bak` is kept |
| `veilkeep check [--fix]` | Health report; `--fix` tokenizes hand-typed real names |
| `veilkeep doctor` | Is the install healthy: server binary, folders, permissions, vault encryption, registration per app. Each problem comes with a fix |
| `veilkeep --version` | Print the version |
| `veilkeep serve [--work]` | Run the MCP server (`veilkeep-mcp` does the same) |
| `veilkeep migrate` | Upgrade data files to the current format (backup kept) |
| `veilkeep export DEST [--with-vault]` | Copy every topic, tokenised as stored, to a new folder or `.zip`; the vault only with `--with-vault` (warns) |
| `veilkeep undo [TOPIC] [--list] [--force]` | Put a topic back to its state before the last change made on this device |
| `veilkeep log [--tool T] [--since DATE] [--until DATE] [--mode M] [--limit N] [--json]` | Show this device's access log (every MCP tool call), filtered; rotated files included |
| `veilkeep review [accept\|reject] [N ...] [--all]` | List, accept or reject saves waiting in `To review` (with `review_saves = true` in `config.toml`) |

## The five tools apps get

| Tool | Does |
|---|---|
| `read_persona(topic?)` | The overview and topic list with one-line summaries, or one topic (very large topics are cut off with a pointer to `search`) |
| `search(query, topic?, limit?, offset?)` | Ranked snippets of the facts that match some words (case- and accent-insensitive word matching), paged and size-capped |
| `remember(topic, fact, section?, new_names?)` | Save a fact; names are tokenized automatically |
| `correct(topic, old, new?)` | Update a fact, or forget (delete) it with an empty `new` |
| `write_for_real(text, to?)` | Fill placeholders with real values into the clipboard or a file |

### The interview prompt

New topics start empty. The server also offers one MCP **prompt**, `interview` (optional
argument `topic`), which apps show in their prompt or slash-command menu (in Claude Code:
`/mcp__veilkeep__interview`). It tells the app to ask you questions topic by topic, based on
the topic templates, and to save each answer with `remember`, using role-based placeholders
and `new_names` for real names, so everything is tokenised by the normal API. Work apps
(`--work`) get a version limited to public topics. It is a prompt, not a tool: apps still get
exactly the five tools above.

## Documentation

The full documentation is published at **<https://sp1thas.github.io/veilkeep/>**. The same pages live in this repo:

- [docs/setup.md](docs/setup.md): setup in detail, optional Syncthing, each app, another device, troubleshooting
- [docs/how-it-works.md](docs/how-it-works.md): design, data flows and file formats
- [docs/format.md](docs/format.md): the on-disk format of topics, vault, config and state, its versions and migrations
- [docs/compatibility.md](docs/compatibility.md): the compatibility promise: what stays stable from 1.0 (your files, the MCP tools) and what doesn't
- [docs/what-the-vendor-sees.md](docs/what-the-vendor-sees.md): what you type, what is stored and what the AI vendor receives, side by side
- [docs/security.md](docs/security.md): what is protected and what isn't
- [docs/comparison.md](docs/comparison.md): how Veilkeep compares with other memory tools for AI apps (as of 2026-12, with sources)
- [docs/limits.md](docs/limits.md): honest limits: placeholders hide names, not context, and the AI vendor sees what you type
- [docs/upgrading.md](docs/upgrading.md): upgrading from 0.1 / persona
- [docs/integrations/pennyloom.md](docs/integrations/pennyloom.md): spec for the optional, read-only Pennyloom integration (not implemented yet)

## Development

From a clone, with uv (and optionally [just](https://just.systems/) for the shortcuts):

```bash
uv sync && uv run pytest
```

```bash
just setup && just test
```

```bash
just inspect --work
```

The second command opens the MCP Inspector (needs Node). See [AGENTS.md](AGENTS.md) for
conventions.

## Licence

[MIT](LICENSE).

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).
