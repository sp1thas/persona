# Data format and versions

Every data file says which version of the data format it uses, so a newer Veilkeep can
upgrade old files safely and an older Veilkeep never misreads files written by a newer one
(for example on another device that upgraded first).

The current format is **2**.

This page is the reference for the files Veilkeep reads and writes. What stays stable across
releases, and what doesn't, is in the [compatibility promise](compatibility.md). A complete
set of format 2 files, exactly as Veilkeep writes them, lives in
[`tests/data/format/v2/`](../tests/data/format/v2/) and is checked by the test suite.

## Files at a glance

| Where | What | Versioned | Synced between devices |
|---|---|---|---|
| `<data_dir>/core.md` | The overview, always visible to every app | yes | yes, if you sync the folder |
| `<data_dir>/topics/<name>.md` | One file per topic | yes | yes, if you sync the folder |
| `<vault_dir>/tokens.yaml` or `tokens.yaml.age` | Placeholder → real value | yes | only if you choose to |
| `<config>` (default `~/.config/veilkeep/config.toml`) | Folders and settings for this device | no | no |
| `<state_dir>/` (default `~/.local/state/veilkeep/`) | Logs, change history, output, backups | no | never |

"Versioned" files carry the `format:` marker described [below](#the-marker) and are covered
by the compatibility promise. The per-device files are described at the
[end of this page](#per-device-files-not-versioned).

## Topic files

A topic file is UTF-8 markdown with optional YAML front-matter:

```markdown
---
format: 2
description: Home, money and the people in it.
private: true
---
# Household

## Money

- Day-to-day account at {{BANK_MAIN}}
- Rent ~€1,000/month

## To review

- Typed by hand, no target yet

### People

- {{PARTNER}} is learning the cello
```

- **File name.** `topics/<name>.md`, where `<name>` is lowercase letters, digits and `-`
  (a name an app passes, like "Side projects", becomes `side-projects`), at most 100
  characters and not a name Windows reserves (`con`, `nul`, `com1`, ...). `core.md` sits
  directly in the data folder. Files starting with `.` and Syncthing conflict copies
  (`*.sync-conflict-*`) are not topics.
- **Front-matter** is optional: a YAML mapping between a first line `---` and the next
  `---`. Veilkeep uses three keys:
  - `format`: the data format version (see [the marker](#the-marker)). Written first, on every save.
  - `description`: one line shown for the topic in the overview. Without it the overview
    lists the topic's section names.
  - `private`: `true` hides the topic from work apps (`veilkeep-mcp --work`). Ignored in `core.md`, which is always visible.

  Any other key is kept as it is when Veilkeep rewrites the file. Front-matter is written
  one key per line, in block style.
- **Body.** A `# Title` line, then sections as `## Section` headings. A **fact** is a line
  that starts with `- ` (dash, space); everything else (blank lines, prose, `###` headings)
  is kept but is not a fact. Apps add facts to a section by name (created at the end if
  missing; a section name is one plain line of at most 60 characters). Facts saved by apps
  are stored tokenised: known real values are replaced by their placeholders.
- **`## To review`** is the review queue. With `review_saves = true`, facts saved by apps
  wait here under `### <target section>` until `veilkeep review` moves them to that section
  or drops them. Bullets directly under `## To review` (no `###`) go to `## Notes` when accepted.
- **HTML comments** (`<!-- … -->`) are hints for you, such as the ones in new topic
  templates. Placeholders inside them don't count as used.
- **Encoding.** UTF-8. A leading byte-order mark and Windows (CRLF) line endings are accepted
  on read.
- **Permissions.** Topic files are written owner-only (`0600`), and the data folder and
  `topics/` are owner-only (`0700`), on every save, not only when created. `veilkeep check`
  reports anything looser and `veilkeep check --fix` tightens it; `veilkeep doctor` warns.
  Not checked on Windows, which has no POSIX permission bits (see
  [security](security.md#windows)).

## Placeholders

A placeholder is `{{NAME}}`: two braces, a name, two braces, with nothing in between. A name
starts with an uppercase letter `A`–`Z`, followed by uppercase letters, digits or `_`
(regular expression `\{\{([A-Z][A-Z0-9_]*)\}\}`). Examples: `{{PARTNER}}`, `{{CITY_HOME}}`,
`{{CHILD_1}}`. Anything else, like `{{partner}}` or `{{2ND}}`, is ordinary text. Name
placeholders after roles, not people.

When an app passes a new name such as `sister` or `{{city home}}`, Veilkeep turns it into
`SISTER` and `CITY_HOME`.

## The vault

The vault maps placeholder names to real values. It is a YAML mapping in `tokens.yaml`, or
the same text encrypted with [age](https://age-encryption.org) in `tokens.yaml.age` (see
[setup](setup.md#encrypting-the-vault-optional); the key is kept in the OS keychain, never in
the file). When both exist, `tokens.yaml.age` is used.

```yaml
# veilkeep vault: TOKEN -> real value. Plaintext; never commit, never paste into a chat.
format: 2
BANK_MAIN:
  note: day-to-day bank
  value: Example Bank
CHILD_1: Sam Example
EMPLOYER:
  value: Acme Analytics
  work: true
PARTNER: Robin Example
```

- **Short form:** `NAME: real value`.
- **Long form:** a mapping with `value` (the real value) and optional keys:
  - `work: true` lets work apps fill this placeholder with `write_for_real`. Accepted as
    `true`, `yes` or `on` (any case); anything else means no. Without it, a work app never
    sees the entry at all.
  - `note`: free text for you. Veilkeep doesn't use it.

  Other keys are kept as they are.
- **Every value is text.** `no`, `0301234` and `1e3` stay exactly as written; YAML's
  conversions to booleans and numbers are switched off.
- **Header and order.** On save Veilkeep writes the header comment, then the `format:`
  line, then the entries sorted by name. Comments you add yourself are not kept.
- **Matching.** Values are matched ignoring case, accents, invisible characters (zero-width
  spaces, soft hyphens, bidi marks) and what sits between their words (spaces, line breaks,
  `-`, `_`, `.`, markdown `*`/`~`), as whole words. Values shorter than 3 characters are never
  replaced automatically. Values added through `new_names` can't contain `{{` or `}}`.
- **Permissions.** The plaintext file is written owner-only (`0600`) in an owner-only folder
  (`0700`); `veilkeep check` reports anything looser.

## The marker

Topic files (`core.md`, `topics/*.md`) carry it in their front-matter:

```markdown
---
format: 2
description: Household money. Income, fixed costs, savings goals.
private: true
---
# Finance
```

The vault (`tokens.yaml`, or the same text inside the encrypted `tokens.yaml.age`) carries it as a top-level key next to the tokens:

```yaml
# veilkeep vault: TOKEN -> real value. Plaintext; never commit, never paste into a chat.
format: 2
PARTNER: Robin Example
CITY_HOME: Springfield
```

Placeholder names are `UPPER_SNAKE_CASE`, so the lowercase `format` key never collides with
a token. In the vault only a whole number counts as the marker; any other `format:` entry is
kept as an ordinary entry, as before.

Rules:

- **No marker means format 2.** Files written before the marker existed load as they are;
  nothing to do after upgrading.
- **Every write adds the marker.** `remember`, `correct`, `check --fix`, `migrate` and new
  vault names write the current version, so files gain it as they are edited.
- **Newer files are refused.** A file with a format higher than this Veilkeep understands is
  never read or changed. Apps see a message like
  `Can't read: …/family.md uses data format 3, but this version of veilkeep only understands formats up to 2 …`;
  `veilkeep check`, `veilkeep migrate` and the leak guard fail with the same text. Upgrade
  Veilkeep on that device (for example `uv tool upgrade veilkeep`).
- **Older files ask for a migration.** A file with a lower format is refused with
  `run veilkeep migrate`.
- Versions before 2 only ever used the first layout below, which had no marker; Veilkeep
  0.1 ignores the marker (in the vault it reads as an unused entry), so files written now
  still load there.

## Versions

| Format | Layout |
|---|---|
| 1 | `core.md` + `modules/*.md` (front-matter `module`, `description`, `covers`, `sensitivity`, `updated`), `policy.yaml`, `inbox/`, `changelog/`. No marker. |
| 2 | `core.md` + `topics/*.md` (front-matter `format`, `description`, `private`), `tokens.yaml` with an optional `format` key. A file without a marker is format 2. |

## Migrating

`veilkeep migrate` finds the oldest file (format 1 when any first-layout folder or file is
present) and runs the steps from that version up to the current one, in order:

1. Refuses, without touching anything, if any file is newer than supported.
2. Backs up the data folder, and the vault file when it is older than current, to
   `<state_dir>/backups/v<from>-<timestamp>/` (owner-only, never synced).
3. Runs each step N → N+1 in turn. Step 1 → 2 moves `modules/` to `topics/`, converts the
   front-matter, moves pending inbox entries into "To review" sections and drops
   `policy.yaml`, `inbox/` and `changelog/`.
4. Tokenises any real names left in the files (`check --fix`).

Running it again on current data is a no-op.

The whole run, from the format check to the final `check --fix`, holds the same write lock
as every save, so an app saving through the MCP server during a migration waits for it to
finish and then saves into the migrated files; nothing it writes is lost or lands in a
half-migrated folder. If another write holds the lock, `migrate` waits up to 120 seconds,
then stops without changing anything and says to run it again.

Migration changes are recorded in `changes.jsonl` with source `migrate`, but `veilkeep undo`
doesn't revert them (not even with `--force`), nor a topic's changes from before its latest
migration: those versions are in the older format, so putting one back would leave a
half-migrated folder. To go back, restore the copy in `backups/`.

### Adding a format (for contributors)

1. Bump `store.FORMAT_VERSION`. Leave `store.BASELINE_FORMAT` at 2: unmarked files stay format 2.
2. Add a function to `migrate.STEPS` keyed by the old version. Steps run inside
   `store.migrating_to(N + 1)`, so `store.load`, `store.save` and `Vault` work on the older
   files and write marker N+1. A step must rewrite every file it versions.
3. Test the step on its own and as part of a chain from format 1, and update this page.
4. Add a `tests/data/format/v<N+1>/` fixture written by the new version. Keep the older
   fixtures: `tests/test_format_golden.py` checks that every one of them still loads.
5. Add a CHANGELOG entry that names the new format and says `veilkeep migrate` is needed.

## Per-device files (not versioned)

These files belong to one device. They carry no format marker and are not covered by the
compatibility promise: their fields may change in any release.

### Config file

`config.toml` (TOML; default `~/.config/veilkeep/config.toml`, or `$VEILKEEP_CONFIG`).
Written by `veilkeep init` (owner-only), read again on every call, so changes need no restart.

| Key | Meaning | Default |
|---|---|---|
| `data_dir` | Folder with `core.md` and `topics/` | none: required (or `$VEILKEEP_DATA_DIR`) |
| `vault_dir` | Folder with the vault | none: names can't be stored or filled (or `$VEILKEEP_VAULT_DIR`) |
| `state_dir` | Per-device folder below | `~/.local/state/veilkeep` (or `$VEILKEEP_STATE_DIR`) |
| `review_saves` | `true`: facts saved by apps wait in `## To review` | `false` |
| `log_max_bytes` | Rotate `access.jsonl` at this size; `0` turns rotation off | `1000000` |
| `log_keep` | Rotated access logs kept (at most 100) | `5` |

Command-line options win over environment variables, which win over the config file.
`data_dir` and `vault_dir` must be separate folders, outside any git repository.

### State folder

Owner-only (`0700`), never synced:

- `access.jsonl`, rotated to `access.jsonl.1` … `access.jsonl.<log_keep>`: one JSON object
  per MCP tool call, with at least `ts` (local time, ISO 8601, seconds), `mode` (`personal`
  or `work`) and `tool`, plus tool-specific fields such as `topic`, `error`, `to` or
  `chars`. Fact text, search queries and vault values are not logged as fields, though an
  `error` message may quote what the app sent (for example the line `correct` couldn't
  find). `veilkeep log` reads it.
- `changes.jsonl`: one JSON object per change to a topic file, used by `veilkeep undo`:
  `id`, `ts`, `device`, `source` (what made the change: `remember`, `correct`,
  `check --fix`, `migrate`, `review`, `undo`), `topic`, and the whole file `before` and
  `after` (as stored, tokenised; `null` when the file didn't exist or was removed). An undo
  adds `undoes` with the `id` it reverted.
- `outbox/`: files written by `write_for_real` with `to="file"`, holding real values (owner-only).
- `backups/v<from>-<timestamp>/`: copies made by `veilkeep migrate` before it changes anything.
- `write.lock`, `log.lock`: lock files that keep several apps from writing at once.
