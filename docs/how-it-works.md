# How it works

## Design in one picture

```text
 app (Claude Code, Desktop, Cursor, …)
   │  MCP over stdio: veilkeep-mcp [--work]
   ▼
 veilkeep-mcp ── read_persona · search · remember · correct · write_for_real
   │
   ├─ data/   core.md, topics/*.md       facts with {{PLACEHOLDERS}} only
   ├─ vault/  tokens.yaml                 {{PLACEHOLDER}} → real value
   └─ state/  access.jsonl, changes.jsonl, outbox/   per device, not synced
```

The code lives in `src/veilkeep/`:

| File | Responsibility |
|---|---|
| `api.py` | The five operations: read, search, remember, correct, write_for_real |
| `server.py` | `veilkeep-mcp`: exposes the operations as MCP tools, logs every call, offers the `interview` prompt |
| `interview.py` | The text of the `interview` prompt, built from the topic templates |
| `store.py` | Topic files: front-matter, sections, add or replace bullets, atomic writes |
| `vault.py` | Tokenize (real → placeholder), fill (placeholder → real), find leaks |
| `config.py` | Folder resolution and safety checks |
| `cli.py` | `init`, `connect`, `disconnect`, `check`, `doctor`, `serve`, `migrate`, `export`, `undo`, `review`, `log`, `--version` |
| `connect.py` (also `disconnect`), `check.py`, `doctor.py`, `migrate.py`, `scaffold.py`, `export.py`, `history.py` (`undo`), `review.py`, `accesslog.py` (`log`, log rotation) | One file per CLI command |
| `guard.py` | Leak guard: pre-commit hook for this repo, `--all` mode for CI |

## Data flows

**Reading.** `read_persona()` returns `core.md` plus the list of topics with a one-line
summary (the front-matter `description`, or the topic's section names when it has none, cut at
200 characters) and fact counts. `read_persona(topic)` returns one topic. A topic (or `core.md`)
longer than 12,000 characters is cut at a line boundary, with a note saying how many facts were
left out and telling the app to use `search`. In work mode, private topics are left out of the
list and refused when asked for.

**Searching.** `search(query, topic?, limit?, offset?)` returns facts that match the query's
words, best first, each with its topic and section. Matching is plain word matching on the
same folded text as tokenising (case, accents and final sigma ignored), no embeddings: a whole
word counts 3, a word prefix 1 (`garden` finds `gardening`), a word in the topic or section name
adds 1, and facts that contain every word rank first. Known real names in the query are first
replaced by their placeholders, so `Robin` finds facts about `{{PARTNER}}`; work apps use only
`work: true` vault entries for this, so a search can't reveal which private value is behind a
token. Results come in pages: `limit` (default 10, at most 50) and `offset`; the reply says the
next offset when there are more. A fact longer than 300 characters is shown as a snippet around
the first match, and one page never holds more than 6,000 characters of snippets. In work mode
private topics are never searched, and `topic=` naming a private topic gets the same answer as
a topic that doesn't exist. The access log records the number of words, matches, the offset and
the topics that matched, never the query.

**Saving.** `remember(topic, fact, section?, new_names?)`:
1. Stores any `new_names` in the vault (refusing to reuse a placeholder for a different value).
2. Replaces every known real value in the fact with its placeholder (ignoring case, accents and
   final sigma, so `Γιώργος`, `ΓΙΩΡΓΟΣ` and `Γιωργος` all match; composed and decomposed Unicode are
   equal; invisible characters such as zero-width spaces are skipped; the words of a value may be
   separated by spaces, line breaks, `-`, `_`, `.` or markdown emphasis, so `Robin-Example` and
   `**Robin** Example` match `Robin Example`; whole words only, longest values first; no stemming,
   so inflected forms such as `Γιώργου` need their own entry). Look-alike letters from another
   alphabet are matched too: `Rоbin` with a Cyrillic `о`, `Ηarry` with a Greek `Η`, or a Latin
   `o` inside `Θεσσαλoνίκη`, using a pruned table from the Unicode confusables data (UTS #39).
   Only single letters from the Latin, Greek, Cyrillic and Armenian alphabets are mapped, and
   only across alphabets: plain ASCII letters are never remapped (`rn` is not `m`, `0` is not
   `O`), letters of one alphabet never merge (Greek `θ` is not `ο`), and a word written wholly in
   another alphabet is a different word (Greek `και` is not the name `Kai`), so Greek and Latin
   names in one vault stay apart. Accented Latin letters such as `ı`, `ø` or `ð` match their
   plain letter.
3. Rejects the fact if it uses a placeholder the vault doesn't know.
4. Looks for details that were written in the clear without a token: capitalised words that look
   like names, email addresses, phone numbers and IBANs (valid checksum). If it finds any,
   **nothing is saved and nothing is tokenised**; the reply lists them. The app then either
   tokenises the personal ones (`new_names`) or repeats the call with `keep=[...]` for values that
   are not personal (a public city, a brand). This is a heuristic: it favours few false alarms,
   so it misses single first names at the start of a sentence (unless the word mixes alphabets,
   like `Rоbin` with a Cyrillic `о`), names written in lowercase,
   all-capital names and unusual phone formats. It is a safety net behind `new_names`, not a replacement for it.
4. Appends it as a bullet under the section (default `## Notes`), creating the topic or
   section if needed, and refusing exact duplicates.

By default there's no approval step: the app reports what it saved and you review in your
editor. Two optional safety nets:

- **Review queue.** With `review_saves = true` in `config.toml`, facts saved by apps wait in the
  topic's `## To review` section, under a `### <section>` heading for the section the app chose,
  and the app is told the fact is queued. `veilkeep review` lists them with numbers;
  `veilkeep review accept 1 3` moves facts to their section (re-tokenised with the current
  vault), `veilkeep review reject 2` deletes them, `--all` does every one. Bullets you put in
  `## To review` by hand go to `## Notes` when accepted. Queued facts went through the same
  tokenising and candidate checks as any save.
- **Change log and undo.** Every change made on a device by `remember`, `correct`,
  `check --fix`, `migrate`, `review` and `undo` is appended to `state/changes.jsonl` (see below).
  `veilkeep undo [topic]` puts the topic (default: the most recently changed one) back to its
  exact text before the last change not yet undone; running it again walks further back.
  `veilkeep undo --list` shows what can be undone. If the file changed since (edited by hand or
  synced from another device), undo refuses unless `--force`; the overwritten text stays in the
  log. Undoing the creation of a topic removes its file. Undo stops at a data migration
  (`veilkeep migrate`, which runs under the write lock like every save): the versions before
  it are in an older format, and the migration's backup is the way back. Syncthing's file versioning remains a
  second, cross-device undo.

**Forgetting.** There is no separate tool: an app forgets a fact with `correct(topic, old)` and
an empty `new`. From the command line, delete the line in your editor or `veilkeep undo` a save.

**Exporting.** `veilkeep export DEST` copies `core.md` and every topic, tokenised exactly as
stored, to a new folder (or to a `.zip` archive when `DEST` ends in `.zip`), owner-only. The
vault is left out unless you pass `--with-vault`, which prints a warning: the export then holds
every real value in plaintext (an encrypted vault is copied as `tokens.yaml.age`, still encrypted
with the key in your keychain). Exports are refused inside a git repository, this code repo and
the data or vault folders.

**Interviewing.** The server offers one MCP prompt, `interview(topic?)`. It returns
instructions, not data: the app should read what is already saved, ask the user a few
questions at a time topic by topic (the outline comes from the bundled templates in
`src/veilkeep/templates/`: each topic's description and sections), and save every answer with
`remember`. The text explains role-based placeholders with `new_names` for real values, and
`keep` for public details that candidate detection flags, so answers go through the same
tokenising and checks as any other fact. Building the prompt reads no config or personal files.
The work server offers it too, restricted to non-private templates; its text says that work
apps can't add `new_names`, and asking it for a private topic returns a short refusal. It is a
prompt rather than a sixth tool, so the tool list stays at five.

**Correcting.** `correct(topic, old, new)` finds the bullet that matches `old` exactly
(after tokenizing it) and replaces it, or removes it if `new` is empty.

**Writing for real.** `write_for_real(text)` fills placeholders with real values and
puts the result in the clipboard or `state/outbox/` (`600` permissions). The app only
gets the location back.

In work mode (`veilkeep-mcp --work`) only tokens marked `work: true` in `tokens.yaml` are filled
(`OFFICE_CITY: {value: Springfield, work: true}`); any other known token makes the call fail, so a
work app can't pull private values into the clipboard. The clipboard is cleared after 60 seconds
if it still holds the filled text (`VEILKEEP_CLIPBOARD_CLEAR_SECONDS`, `0` disables). Every call is
logged to `access.jsonl` with the text size and destination, never the text.

## File formats

Topic files and the vault carry a data format version (`format: 2`); see
[format.md](format.md) for the versions, how newer files are refused and how `veilkeep
migrate` upgrades older ones.

### Config: `~/.config/veilkeep/config.toml` (per device)

```toml
data_dir = "/Users/me/sync/veilkeep/data"
vault_dir = "/Users/me/sync/veilkeep/vault"
state_dir = "/Users/me/.local/state/veilkeep"   # optional, this is the default
review_saves = true                              # optional: queue saves from apps for `veilkeep review`
log_max_bytes = 1000000                          # optional: rotate access.jsonl at this size (0: never)
log_keep = 5                                     # optional: rotated access logs kept (access.jsonl.1 … .5)
```

Environment variables `VEILKEEP_DATA_DIR`, `VEILKEEP_VAULT_DIR`, `VEILKEEP_STATE_DIR` and
`VEILKEEP_CONFIG` override it, and command-line flags override those. Apps usually don't
pass your shell environment to MCP servers, so the config file is the reliable option.

### Topic file: `topics/<name>.md`

```markdown
---
format: 2
description: Household money. Income, fixed costs, savings goals.
private: true
---
# Finance

## Fixed costs

- Rent ~€1,150/month
- After-school club ~€250/month (since 2025-09)

## To review

- {{PARTNER}} prefers paying bills from {{BANK_MAIN}}
```

- Front-matter is optional; `format` (added on every write), `description` and `private` are the only keys used.
- Facts are lines starting with `- `. Anything else (prose, comments) is kept as-is.
- `## To review` holds facts that need sorting; `veilkeep check` counts them.
- `core.md` is the same format, needs no front-matter (only `format` once written), and is never private.

### Vault: `vault/tokens.yaml`

```yaml
format: 2
PARTNER: Robin Example
CITY_HOME: Springfield
BANK_MAIN: {value: Example Bank, note: day-to-day bank}
```

Placeholder names are `UPPER_SNAKE_CASE` and named by role. Edit the file directly to
change a value (for example after a move); everything that uses the placeholder
follows. Values shorter than 3 characters aren't tokenized automatically.

Optionally the vault is encrypted on disk as `vault/tokens.yaml.age` instead (an ASCII-armored
[age](https://age-encryption.org) file, same YAML inside), with the key in the OS keychain. When
that file exists Veilkeep reads and writes it transparently; to edit a value by hand, turn
encryption off, edit, and turn it on again. See [setup](setup.md#encrypting-the-vault-optional).

### Access log: `state/access.jsonl`

```json
{"ts": "2026-11-09T10:21:44", "mode": "work", "tool": "read_persona", "topic": "career"}
{"ts": "2026-11-09T10:22:05", "mode": "work", "tool": "search", "topic": null, "terms": 2, "total": 3, "offset": 0, "returned": 3, "topics": ["career"]}
```

When the file reaches `log_max_bytes` (default 1 MB; `0` turns rotation off) it becomes
`access.jsonl.1`, older copies move up to `.2`, `.3` and so on, and copies past `log_keep`
(default 5; `0` keeps none) are deleted. Rotation takes its own lock, so apps writing at the same
time rotate once; if a rename fails (on Windows a file another process has open can't be renamed)
the line is still appended and rotation is retried on the next call.

`veilkeep log` shows the log, rotated copies included, oldest first, the most recent 50 entries by
default: `--tool remember` (repeat or comma-separate for several), `--since 2026-11-01`,
`--until 2026-11-09` (a date means the whole day; `YYYY-MM-DDTHH:MM` is also accepted), `--mode
work`, `--limit N` (`0`: all) and `--json` for the raw lines.

### Change log: `state/changes.jsonl`

One JSON line per change on this device, appended and never rewritten (`600`):

```json
{"id": "3f2a9c1b7d4e", "ts": "2026-11-09T10:25:12", "device": "laptop", "source": "remember", "topic": "career", "before": "---\nformat: 2\n…", "after": "---\nformat: 2\n…"}
```

`before` and `after` are the whole topic file (tokenised, as stored; `null` when the file did not
exist). An `undo` line also has `undoes` with the id it reverted. The log grows with every change
and isn't rotated, since undo needs it; delete it to start over (you lose the undo history).

## Design choices

| Choice | Why |
|---|---|
| MCP tools (plus one optional prompt), stdio only | Every MCP app supports tools; the `interview` prompt is a convenience for apps that show prompts; nothing listens on the network |
| Usage rules in the server's instructions and tool descriptions | No per-app instruction files to install or keep in sync |
| Tokenizing in the server, not the model | Known names are caught every time, whatever the app does |
| Save first, review later (queue optional) | Fewer interruptions by default; `review_saves` for people who want to approve saves; `undo` and Syncthing versioning for mistakes |
| Two access levels (personal, work) | Covers the real need without a policy file |
| Config and files re-read on every call | Changes from other devices apply immediately |
| Temp file + rename for every write | Syncthing never syncs a half-written file |
