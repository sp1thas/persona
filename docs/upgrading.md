# Upgrading

## From 0.1 (or "persona") to the 0.9 beta

The beta is a drop-in upgrade for your data: nothing in your topics or vault has to be
converted by hand. Do these steps once per device.

1. **Install from PyPI** instead of the clone (optional but recommended):

   ```bash
   uv tool install veilkeep
   ```

   If you keep using a clone, pull and run `just setup` (or `uv sync`) again.

2. **Reconnect your apps.** The registered command changed (absolute paths, a separate
   `veilkeep-work-mcp` for work apps, `uvx` support), and more apps are supported:

   ```bash
   veilkeep connect --all
   ```

   Old `persona` entries are replaced. `veilkeep doctor` then shows, per app, whether
   Veilkeep is registered and in which mode.

3. **Check your data.**

   ```bash
   veilkeep doctor
   ```

   ```bash
   veilkeep check
   ```

   Topic files and the data folder are now owner-only, like the vault (mode `600` for files,
   `700` for folders). Files from earlier versions keep their old permissions until they are
   rewritten, so `veilkeep check` reports them and exits with an error until you run, once on
   each device:

   ```bash
   veilkeep check --fix
   ```

   Syncthing carries the new permissions to your other devices; that is intended. Windows
   does not use these permissions, so nothing changes there.

   Files from the very first layout (`modules/`, `inbox`, `policy.yaml`) still need
   `veilkeep migrate`, which makes a backup first. Apps can stay open: a save made while it
   runs waits for it to finish. Files without a format marker are read as
   the current format and get `format: 2` the next time they are written. A file written by a
   newer Veilkeep is refused with a message instead of being changed.

## What behaves differently

- **Untokenised details are refused.** `remember` and `correct` no longer save a fact that
  still contains something that looks like a name, email, phone number or IBAN without a
  token. The app is told to tokenise it (`new_names`) or confirm it as written (`keep`).
- **Matching ignores accents and case**, Greek included, so a stored value is found in more
  spellings than before.
- **A fifth tool, `search`**, and an **`interview` prompt** are offered to apps. Very large
  topics are cut off in `read_persona` with a pointer to `search`.
- **Topic front-matter** is written one key per line, with the `format` marker first.
- **New commands:** `doctor`, `disconnect`, `export`, `undo`, `review`, `log`, and
  `--version`. `init` asks for folders (with defaults) when run without them.
- **Opt-in features** that are off unless you turn them on: vault encryption
  (`uv tool install 'veilkeep[encrypt]'`, then `veilkeep init --encrypt-vault`), the review queue
  (`review_saves = true` in `config.toml`) and access-log rotation settings
  (`log_max_bytes`, `log_keep`; rotation at 1 MB is on by default).
- **Per-device change log:** `state/changes.jsonl` records each change so `veilkeep undo`
  can restore it. It is never synced; delete it if you don't want the history.

## Deprecated, removed in a later release

- The `persona` and `persona-mcp` commands (they print a notice and still work).
- `PERSONA_*` environment variables and the old default folders (still honoured).
