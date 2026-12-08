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
   └─ state/  access.jsonl, outbox/       per device, not synced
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
| `cli.py` | `init`, `connect`, `disconnect`, `check`, `doctor`, `serve`, `migrate`, `--version` |
| `connect.py` (also `disconnect`), `check.py`, `doctor.py`, `migrate.py`, `scaffold.py` | One file per CLI command |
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
   equal; whole words only, longest values first; no stemming, so inflected forms such as
   `Γιώργου` need their own entry).
3. Rejects the fact if it uses a placeholder the vault doesn't know.
4. Looks for details that were written in the clear without a token: capitalised words that look
   like names, email addresses, phone numbers and IBANs (valid checksum). If it finds any,
   **nothing is saved and nothing is tokenised**; the reply lists them. The app then either
   tokenises the personal ones (`new_names`) or repeats the call with `keep=[...]` for values that
   are not personal (a public city, a brand). This is a heuristic: it favours few false alarms,
   so it misses single first names at the start of a sentence, all-capital names and unusual
   phone formats. It is a safety net behind `new_names`, not a replacement for it.
4. Appends it as a bullet under the section (default `## Notes`), creating the topic or
   section if needed, and refusing exact duplicates.

There's no approval step: the app reports what it saved, you review in your editor, and
Syncthing's file versioning is the undo.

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

### Access log: `state/access.jsonl`

```json
{"ts": "2026-11-09T10:21:44", "mode": "work", "tool": "read_persona", "topic": "career"}
{"ts": "2026-11-09T10:22:05", "mode": "work", "tool": "search", "topic": null, "terms": 2, "total": 3, "offset": 0, "returned": 3, "topics": ["career"]}
```

## Design choices

| Choice | Why |
|---|---|
| MCP tools (plus one optional prompt), stdio only | Every MCP app supports tools; the `interview` prompt is a convenience for apps that show prompts; nothing listens on the network |
| Usage rules in the server's instructions and tool descriptions | No per-app instruction files to install or keep in sync |
| Tokenizing in the server, not the model | Known names are caught every time, whatever the app does |
| Save first, review later | Fewer interruptions; files are plain text and versioned by Syncthing |
| Two access levels (personal, work) | Covers the real need without a policy file |
| Config and files re-read on every call | Changes from other devices apply immediately |
| Temp file + rename for every write | Syncthing never syncs a half-written file |
