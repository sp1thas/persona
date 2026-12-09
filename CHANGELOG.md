# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security
- Topic files and the data folder are now owner-only, like the vault: `core.md` and `topics/*.md` are written with mode `600` (every save, not just new files), and the data folder and `topics/` are `700`, including when created by `veilkeep init`, by a first save and by `veilkeep migrate` (whose backup copy is owner-only too). Files from earlier versions keep their mode until rewritten: `veilkeep check` reports group- or world-readable ones, `veilkeep check --fix` tightens them, and `veilkeep doctor` warns. Syncthing carries the owner-only bits to other devices, which is intended (see the sync section of the setup guide). Not checked on Windows, which has no POSIX permission bits. (#93)
- Invisible characters no longer hide a stored name from tokenising: zero-width spaces and joiners, word joiners, soft hyphens, bidi marks, BOMs and variation selectors inside a name (`Rob​in Example`) are skipped when matching, and `veilkeep check` finds such names in hand-edited files. Save-time detection of unstored names ignores them too.
- Error messages never quote file contents: a syntax error in `tokens.yaml` or in a topic's front-matter used to include the offending line (possibly a real value) in the tool reply and the access log; it now gives the line and column only.
- Work apps skip private topics before checking their data format, so a private topic in a newer format (or another broken state) no longer makes work-mode reads fail with an error naming the file.
- The words of a stored value now match when joined by `-`, `_`, `.` or markdown emphasis as well as whitespace (`Robin-Example`, `robin.example@…`, `**Robin** Example`).
- Vault values containing `{{` or `}}` are refused (they would rewrite existing placeholders on every save). Topic names longer than 100 characters and Windows device names (`con`, `nul`, ...) are refused with a clear message.

### Documentation
- `docs/review/brief.md`, the brief for the external review of the tokeniser and work mode: scope, the security claims to test, threat model, code map, how to run the suite and the tokenisation benchmark, attack ideas, how to report (private advisory or public issue), a findings template and an invitation text for reviewers. `docs/review/internal-pre-review.md` lists the 21 probes of the internal pre-review, their results and severities, what was fixed and what was filed; the probes are tests in `tests/test_pre_review_probes.py`. Both are linked from `docs/security.md` and in the site's Reference section.
- The honest limits page now covers look-alike letters from other alphabets, markup inside a word and lowercase names.
- Data format 2 is frozen for 1.0. `docs/format.md` is now the full on-disk reference: topic files (front-matter keys, sections, facts, the `## To review` queue, HTML comment hints), the `{{NAME}}` placeholder grammar, the vault's short and long forms (`value`, `work`, `note`) and its encrypted `.age` variant, plus the per-device config keys and state files (`access.jsonl`, `changes.jsonl`, `outbox/`, `backups/`).
- `docs/compatibility.md`, the compatibility promise: from 1.0 every older data format keeps loading (migrated forward by `veilkeep migrate`), format changes come only with a migration and a CHANGELOG entry, newer formats are refused with a clear message, and MCP tool and parameter names stay stable within a major version. Lists what is not covered (access and change log fields, command output, wording, Python modules). Linked from the README, the format page and the site.
- `docs/integrations/pennyloom.md`: a spec (not implemented) for Pennyloom reading household facts from Veilkeep over MCP. Optional and off by default on both sides, read-only (`read_persona` and `search` for allow-listed topics only), personal server only, placeholders kept as placeholders, with the data flow, logging, failure modes, versioning assumptions and open questions. The implementation is tracked in sp1thas/pennyloom#99. The docs site gets an Integrations section (the sync script now also copies `docs/integrations/`), and `tests/test_integration_specs.py` fails if a tool or parameter the spec names is renamed.
- The honest limits page now says where matching falls short: inflected forms, nicknames, unstored details, short values and common-word values.

### Changed
- Releases no longer depend on PyPI: the GitHub release (package files, SBOM, attestations) is created from the build, and the PyPI job runs only when the `PUBLISH_PYPI` repository variable is `true`. Install docs say how to install from GitHub until the package is on PyPI.
- Tokenising folds the text once per save instead of once per vault entry: much faster with large vaults (500 entries and a 2,000-character fact: about 1.1 s before, 0.04 s now).

### Added
- Golden format fixtures in `tests/data/format/v1/` and `v2/`: every format must keep loading (migrating first where needed), current files must be written back byte for byte, and the version stated in `docs/format.md` must match the code.
- Documentation and landing site at https://sp1thas.github.io/veilkeep/ (Astro Starlight in `site/`, deployed to GitHub Pages from `main`). The pages are generated from `docs/` and the README at build time, so those stay the single source. Linked from the README and the package's `Documentation` URL.
- Demo: a reproducible terminal recording (`demo/demo.tape`, rendered with vhs to `demo/veilkeep-demo.gif` and embedded in the README and on the site's home page) of a personal app reading a private topic, a work app not seeing it, `remember` turning a real name into a placeholder and `write_for_real` filling placeholders locally. It runs the fake example persona in a temp folder through a tiny MCP client (`demo/vk.py`, covered by `tests/test_demo.py`); a "Demo GIF" workflow re-renders it on manual dispatch or when `demo/` changes. Shot list for a future video in `demo/README.md`.
- `docs/what-the-vendor-sees.md`: what you type, what is stored and what the AI vendor receives, side by side, with the fake persona.
- `docs/limits.md`, "Honest limits": what the AI vendor still sees (everything you type, the facts apps read, real values in tool calls such as `new_names`), why placeholders hide names but not context, and what Veilkeep does and does not protect, with examples from the fake persona. Linked from the README, `docs/security.md` and the site.
- `docs/comparison.md`: a dated comparison (as of 2026-12) with the official MCP memory server, Basic Memory, Mem0, OpenMemory, Supermemory, Zep/Graphiti and claude-mem, based on their public READMEs and docs, with sources and a list of cases where another tool fits better. Linked from the README and the site.
- Registry listing files: `server.json` for the official MCP registry (`io.github.sp1thas/veilkeep`, PyPI package `veilkeep`, stdio, run as `uvx veilkeep serve`), the registry's `mcp-name` ownership marker in the README, and `smithery.yaml` for a local stdio listing on Smithery. `docs/listings.md` is the submission checklist with ready-to-paste text for the official registry, Smithery, PulseMCP, mcp.so, Glama and the awesome-mcp-servers lists; releases now bump `server.json` too (see RELEASING.md).

### Fixed
- A sentence repeated in the work-mode row of `docs/security.md`.
- `veilkeep migrate` now holds the write lock for the whole run (format check, backup, steps and the final `check --fix`), so a save from an app during a migration waits for it instead of landing between the backup and a step or in a half-migrated folder. If another write holds the lock, migrate waits up to 120 seconds, then stops without changing anything and says so. `veilkeep undo` no longer reverts migration changes (or a topic's changes from before its latest migration), which would have restored older-format files; it points to the migration backup instead (#92).

## [0.9.0b1] - 2026-12-08

First beta. Upgrading from 0.1 or persona: see docs/upgrading.md.

### Added
- Optional vault encryption (`pip install 'veilkeep[encrypt]'`, which adds `pyrage` and `keyring`): `veilkeep init --encrypt-vault` stores the vault as `tokens.yaml.age` (age, ASCII-armored) with its key in the OS keychain, one entry per vault folder, and prints the key once to save in a password manager. `--identity-file FILE` imports the key on another device (checked against the vault first); `--decrypt-vault` turns it off. The MCP tools, `check`, `migrate` and the commit guard read and write the encrypted vault transparently; `doctor` reports whether encryption is on and whether this device can open the vault. Plaintext stays the default and existing vaults load exactly as before. Threat model in `docs/security.md`.
- Release pipeline for the beta: releases need a GitHub-verified signed tag, pass `pip-audit`, ship a CycloneDX SBOM with provenance attestations, take their notes from this changelog and are marked as pre-releases when they are one. Upgrade guide in `docs/upgrading.md`.
- Access log rotation: `access.jsonl` is rotated when it reaches `log_max_bytes` (config.toml, default 1 MB, `0` turns it off), keeping `log_keep` older copies (`access.jsonl.1` … , default 5). Rotation is locked across processes and never loses a line when a rename fails (Windows).
- `veilkeep log [--tool T] [--since DATE] [--until DATE] [--mode personal|work] [--limit N] [--json]`: shows this device's access log, rotated copies included, filtered by tool, date and mode.
- Change log and `veilkeep undo [TOPIC] [--list] [--force]`: every change made on a device by `remember`, `correct`, `check --fix`, `migrate`, `review` and `undo` is appended to `state/changes.jsonl` (per device, owner-only, never synced) with the topic file before and after. `undo` restores a topic to its exact previous state, walking further back when repeated, and refuses when the file changed since unless forced.
- `veilkeep export DEST [--with-vault]`: copies every topic, tokenised as stored, to a new folder or `.zip` archive, owner-only. The vault is included only with `--with-vault`, which warns. Refused inside git repositories and the data or vault folders.
- Review queue: with `review_saves = true` in `config.toml`, `remember` from apps puts facts in the topic's `To review` section (grouped by their target section) and says so; `veilkeep review` lists them and `review accept|reject N ... | --all` moves them to their section or deletes them.
- Forgetting a fact is `correct` with an empty `new` (documented; no new tool).

- `search` MCP tool (the fifth tool): ranked snippets of the facts matching some words, with an optional `topic`, paged with `limit` (default 10, at most 50) and `offset`. Plain word matching, case- and accent-insensitive like tokenising; real names in the query match their placeholders (work apps: `work: true` entries only). One page holds at most 6,000 characters, and long facts are shown as a 300-character snippet around the match. Work apps never search private topics, and a private `topic=` is answered like a missing one. Every call is logged without the query.
- Size caps for `read_persona`: a topic (or `core.md`) over 12,000 characters is cut at a line boundary with a note telling the app to use `search`. The overview shows a one-line summary per topic (its `description`, or its section names when it has none, at most 200 characters).
- `veilkeep doctor`: checks the server binaries apps will start, the configured folders and data format, file permissions (on Windows it says they can't be verified and checks the vault's location), and for every installed app whether Veilkeep is registered with a command that exists. Each failed check prints a fix; exit code 1 if any check fails. Read-only.
- `veilkeep disconnect <app>|--all [--dry-run]`: removes Veilkeep's entry, and the pre-rename `persona` entry when it runs `persona-mcp`, from an app's config (or `claude mcp remove` for Claude Code). Other servers and settings are kept, and the previous file is saved as `.bak`.
- `veilkeep --version`.
- `veilkeep connect --all` connects every supported app whose config folder exists, skips (and lists) the rest, and keeps going if one app fails. New targets: Windsurf, Zed (`context_servers`), VS Code (user `mcp.json`, `servers`) and Gemini CLI, alongside Claude Code, Claude Desktop, Cursor and Codex. Config paths now follow each app's conventions on macOS, Linux (`$XDG_CONFIG_HOME`) and Windows (`%APPDATA%`); Codex honours `$CODEX_HOME`. JSON configs with comments or trailing commas (VS Code, Zed) are read; invalid JSON is left untouched with a clear error. `.bak` copies are kept as before.
- `interview` MCP prompt (optional `topic` argument): the app asks the user questions topic by topic, based on the topic templates, and saves each answer through `remember` with role-based placeholders and `new_names`, so new users don't start from empty files. The work server offers it for public topics only. The tool list is unchanged (four tools).
- Release workflow: a signed `v*` tag builds, smoke-tests and attests the package and publishes it to PyPI through trusted publishing (no stored token), then creates the GitHub release. See RELEASING.md. Install docs now use `uv tool install veilkeep`, `uvx` and `pipx`; `just` is only a development convenience.
- `veilkeep init` without folders asks for them in a terminal, with defaults `~/veilkeep/data` and `~/veilkeep/vault`; pressing Enter at every question completes the setup. Without a terminal, or with `--yes` / `-y`, it uses the defaults without asking. Once folders are configured, re-running asks nothing. The existing checks (separate folders, outside any git repository) still apply.
- Data format version marker: topic front-matter and `tokens.yaml` carry `format: 2`, added on every write. Files without it load as format 2, so existing data needs no action. Files in a newer format are refused with a clear "upgrade veilkeep" message by the MCP tools, `check`, `migrate` and the leak guard; older ones point to `veilkeep migrate`. `migrate` is now a framework of ordered steps (format N to N+1) with a backup first; the first-layout conversion is step 1 to 2. Documented in `docs/format.md`.
- Tokenisation edge-case tests (overlaps, values under the minimum length, Unicode, regex-special characters) and a benchmark corpus (`tests/data/tokenisation_corpus.yaml`) whose score is printed in the CI run summary.
- Candidate detection: `remember` and `correct` refuse a fact that still holds an untokenised name, email, phone number or IBAN, list the candidates and save nothing until the app tokenises them (`new_names`) or confirms them as written (`keep`).
- Accent-insensitive, case-folded matching (Unicode NFKD): Greek accents, capitals and final sigma, and composed or decomposed forms, are found and replaced. Whole-word boundaries are unchanged; no stemming.
- Tests for `cli`, `connect` (JSON and TOML edits, `.bak`, pre-rename entries, Claude Code registration), topic-file edge cases, work-mode `correct` and `write_for_real` through the server, and a real stdio round trip for the personal server. CI reports coverage (floor 80%) in the run summary.
- MIT licence and package metadata (authors, keywords, classifiers, project URLs).
- SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md and this changelog.
- GitHub Actions: CI on Linux, macOS and Windows (ruff, mypy, pytest), `pip-audit` and CodeQL, with actions pinned by SHA.
- Dependabot for uv and GitHub Actions; issue forms and a pull request template.
- ruff and mypy configuration; dev dependencies `ruff`, `mypy`, `types-pyyaml`.

### Security
- Windows: `docs/security.md` states what protection Windows users get (files inherit their folder's ACL; Veilkeep does not set or read ACLs) and how to tighten it by hand. `veilkeep check` on Windows now says explicitly that file permissions are not verified, and warns when the vault is outside the user profile or inside OneDrive, instead of skipping silently.
- Work mode is now structural: `veilkeep connect <app> --work` registers a separate `veilkeep-work-mcp` command that is work mode by construction, drops private topics and non-`work` vault entries as soon as it parses them, and answers for a private topic exactly as for a missing one. Tested over a real stdio round trip; `docs/security.md` states what is and is not guaranteed.
- The leak guard fails closed: a configured vault that is missing or unreadable blocks the commit, and binary files are scanned too. New `--all`, `--strict` and `--vault-file` options, and a GitHub Actions template (`templates/github/veilkeep-guard.yml`) that runs the same check in CI, where `--no-verify` can't skip it.
- `write_for_real` in work mode only fills tokens marked `work: true` in the vault, so a prompt-injected work app can no longer pull private values (such as a partner's name) into the clipboard or a file. Refusals are logged.
- `access.jsonl` now records the text size (`chars`) and destination of every `write_for_real` call.
- The clipboard is cleared 60 seconds after `write_for_real` fills it, only if it still holds that text. Set `VEILKEEP_CLIPBOARD_CLEAR_SECONDS` to change the delay, or `0` to turn it off.

### Fixed
- `veilkeep connect` run through `uvx` registers `uvx --from veilkeep veilkeep-mcp` (or `veilkeep-work-mcp`) instead of an absolute path into uv's cache, which broke once the cache was cleaned. Persistent installs (tool, pipx, venv, editable) still register the absolute path of the binary next to the running CLI. The Codex config now escapes the command, so Windows paths are valid TOML.
- The "data must live outside the code repo" check only applies when running from a source checkout (editable install); an installed wheel no longer derives a bogus repo root from site-packages.
- `remember`'s `section` is reduced to one plain line (no newlines, `#` headings or markup, at most 60 characters), so an app can no longer inject headings into a topic file.
- `veilkeep check` now also scans front-matter (for example a topic `description`) for real names, and `--fix` tokenises it.
- Input limits with clear errors: facts and corrections up to 2,000 characters, `new_names` up to 20 entries with values up to 200 characters.
- The vault loads every value as a string, so `no`, `yes`, `0301234`, `2026-01-02` or `12:30` are no longer turned into booleans, numbers or dates; they round-trip unchanged. Invalid YAML in the vault or front-matter gives a clear error.
- Topic files with CRLF line endings, a BOM or trailing spaces after `---` parse correctly, and `correct` ignores extra whitespace when matching a fact and suggests the closest saved line when nothing matches.
- Work mode no longer works as a token oracle: `remember` and `correct` tokenise only against vault entries marked `work: true`, so a guessed private value is never matched or acknowledged; unknown-name and `write_for_real` errors read the same for private and non-existent tokens; work apps can't add vault names (a collision would reveal a hidden token).
- Concurrent writers no longer lose updates: `remember`, `correct` and `check --fix` take a cross-process lock (new dependency `filelock`), and temp files get unique names.
- Private files are created owner-only from the start: the vault, outbox files, config file and `access.jsonl` get mode `600` and their folders `700`, closing a window where they briefly had umask permissions.
- File I/O uses UTF-8 explicitly, so non-ASCII text is no longer mangled on Windows.
- `persona check` no longer reports false "readable by other users" problems on Windows.

### Changed
- `veilkeep init` and other config writes keep settings other than the folder paths.
- One local folder is the default setup; Syncthing is optional. `init` and `check` no longer flag folders outside Syncthing; `init` mentions syncing once, as a tip.
- Topic front-matter is written in block style (one key per line) instead of `{description: …, private: true}`.
- Renamed the project from persona to **Veilkeep**: Python package `veilkeep`, commands `veilkeep` and `veilkeep-mcp`, environment variables `VEILKEEP_*`, default folders `~/.config/veilkeep` and `~/.local/state/veilkeep`, and the MCP server name `veilkeep`. The MCP tool names (`read_persona`, `remember`, `correct`, `write_for_real`) are unchanged.
- Existing installs keep working for one release: the `persona` and `persona-mcp` commands (with a deprecation note), the `PERSONA_*` variables and the old default folders are still honoured, and `veilkeep connect <app>` replaces the old `persona` registration. They will be removed in a later release.
- Narrowed optional paths and chained `SystemExit` errors so mypy and ruff pass (no behaviour change).

## [0.1.0]

Initial public release.
