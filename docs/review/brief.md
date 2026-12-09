# External review brief

This brief is for people reviewing Veilkeep's tokeniser and work mode from the outside. It
says what to look at, which claims to try to break, how to run things, and how to report
what you find. Before this external review, an [internal pre-review](internal-pre-review.md)
probed the same areas; read it so you don't repeat what is already known.

Everything here uses the **fake persona** in [`examples/`](../../examples/data/core.md)
(`Robin Example`, `Sam Example`, `Springfield`, ...). Please use fake values only, in tests,
reports and screenshots.

## What Veilkeep is, in two paragraphs

Veilkeep is a local MCP server (stdio, no network) that holds what a user wants AI apps to know
about them in markdown "topic" files. Real names, places and identifiers live in a separate
vault (`tokens.yaml`, optionally age-encrypted) and appear in topic files only as role-based
placeholders such as `{{PARTNER}}`. Every save swaps known real values for their placeholders
(the **tokeniser**); apps read placeholders; `write_for_real` fills placeholders with real
values on the user's machine and returns only where it put the result (clipboard or a file).

Apps connected as **work apps** run a separate command, `veilkeep-work-mcp`, that never shows
topics marked `private: true` and only knows vault entries marked `work: true`. It is the same
five tools, with private data dropped as soon as it is parsed.

## Scope

In scope, in order of interest:

| Area | Code | What to look at |
|---|---|---|
| Tokeniser | [`vault.py`](../../src/veilkeep/vault.py): `_fold`, `ignorable`, `_foldings`, `_patterns`, `tokenize`, `leaks`, `match`, `add` | Can a stored value reach a topic file (or an app) without being replaced? Can tokenising corrupt text or placeholders? |
| Save-time detection | [`detect.py`](../../src/veilkeep/detect.py) | Names, emails, phone numbers and IBANs written in the clear without a placeholder. A heuristic: misses are expected, but systematic bypasses are interesting |
| Confirmation flow | [`api.py`](../../src/veilkeep/api.py): `remember`, `correct`, `_confirm`, `Unconfirmed`, `_store_names`, `_check_tokens` | Can a caller save untokenised details without `keep`, or make the reply reveal something it shouldn't? |
| Work mode | [`work.py`](../../src/veilkeep/work.py), the `work=` paths in `api.py`, `store.load_visible`, `store.load_all(public_only=True)`, `Vault(work_only=True)` | Can a work app read, list, search, probe, change or fill anything private, through results, errors, timing of answers or side effects? |
| Search | `api.search`, `_score`, `_snippet` | Private facts or vault values in results, snippets, counts or errors |
| Writes and locking | [`store.py`](../../src/veilkeep/store.py): `atomic_write`, `write_lock`, `save`, `restore`, `recording`, `topic_name`, `clean_section`, `add_fact`, `replace_fact` | Lost updates, partial files, path traversal, markup or front-matter injection |
| Encryption | [`encryption.py`](../../src/veilkeep/encryption.py) | Key handling (OS keychain), plaintext left behind on enable/disable, error messages |
| Tool surface | [`server.py`](../../src/veilkeep/server.py) | What each tool returns and logs; the five tools and the `interview` prompt |
| Access log | [`accesslog.py`](../../src/veilkeep/accesslog.py) and the `log()` calls in `server.py` | Vault values, queries or fact text ending up in `access.jsonl` |

Out of scope:

- What the user types in a chat, and real values a model writes into tool calls (`new_names`,
  `keep`, search queries). The vendor sees those by design; see [Honest limits](../limits.md).
- Re-identification from context (ages, jobs, places by description). Documented, not claimed.
- Anything that needs the user's OS account: an app with shell or file access can read the
  vault and topic files directly. Work mode is not a sandbox.
- Inflected forms, nicknames and misspellings of stored names (documented; stemming is out of scope).
- Vulnerabilities in dependencies without a demonstrated impact on Veilkeep (report upstream).
- The docs site (`site/`), the demo and the release workflow, unless they leak data.

## Security claims to test

These are the claims made in [Security and privacy](../security.md) and
[Honest limits](../limits.md). A finding is anything that breaks one of them, or a claim we
should not be making.

1. **Known values never reach topic files through Veilkeep's own writes.** Every write
   (`remember`, `correct`, `check --fix`, `review`, `undo`, `migrate`) tokenises, ignoring case,
   accents, composed/decomposed forms, invisible characters and the separators between a value's
   words. Values under 3 characters are exempt.
2. **Tools never return vault values.** No tool result, error message or prompt contains a real
   value from the vault; `write_for_real` returns a location, not the text.
3. **Work apps can't read, list, probe for, change or fill private topics and non-`work` vault
   values,** through any of the five tools. Answers for a private topic or token are identical to
   answers for one that doesn't exist. Two leaks are documented: a work app can tell that a
   private topic name is taken when creating a topic with that name, and the work process reads
   (then discards) the private files while loading.
4. **Work apps can't add vault names** (so they can't probe for collisions with hidden values).
5. **The mode can't be switched by the model.** It is fixed by the command in the app's config.
6. **Untokenised details are refused, not saved,** unless the caller lists them in `keep`
   (heuristic: not every name is detected).
7. **No lost updates or half-written files** when several apps write at once: read-modify-write
   cycles run under one file lock; files are written to a temp file and renamed.
8. **Owner-only files** for the vault, outbox, access log, change log and config (`0600`,
   folders `0700`), with no window where they are more open. Not claimed for Windows.
9. **The access log never records search queries, fact text or vault values.**
10. **Vault encryption** protects copies at rest, sync providers and backups, not a logged-in session.

## Threat model in short

| Actor | Can | Should not be able to |
|---|---|---|
| A personal-mode app (and its vendor) | Read all topics (placeholders), save facts, fill text into the clipboard or outbox | Receive real vault values from storage; store known real values in topic files |
| A work-mode app | Read public topics, save to public topics, fill `work: true` placeholders | Learn anything about private topics or other vault entries, beyond the two documented leaks |
| A prompt-injected model in either mode | Call any tool with any arguments | More than the mode allows (above) |
| Another local user | Nothing by design | Read the vault, outbox or logs (POSIX permissions) |
| Sync providers and backups | Store files | Read the vault when encryption is on |

Not defended: the user's own OS account (malware, apps with shell access), the vendor's view of
the conversation, and context that identifies without names.

## Code map

```
src/veilkeep/
  vault.py        placeholders: _fold (Unicode folding), tokenize, leaks, fill, Vault(work_only)
  detect.py       save-time heuristic for names, emails, phones, IBANs
  api.py          read, search, remember, correct, write_for_real (+ work=True paths)
  store.py        topic files: parse, load_visible/load_all, atomic_write, write_lock, change log
  server.py       veilkeep-mcp: the five tools, what they return and log
  work.py         veilkeep-work-mcp: work mode by construction
  accesslog.py    access.jsonl and its rotation
  encryption.py   optional tokens.yaml.age (age + OS keychain)
  check.py        veilkeep check [--fix]: finds stored values left in topic files
  guard.py        pre-commit / CI check for vault values in a repo
tests/            pytest; fixtures copy examples/ into tmp_path
tests/test_pre_review_probes.py   the internal pre-review probes (P1-P21)
tests/data/tokenisation_corpus.yaml   tokenisation benchmark corpus
```

Useful existing tests to start from: `test_token_oracle.py` (work-mode probing),
`test_work_server_stdio.py` (a real stdio round trip with the work server),
`test_unicode_matching.py`, `test_tokenisation_benchmark.py`, `test_concurrency.py`,
`test_permissions.py`.

## Running things

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/sp1thas/veilkeep && cd veilkeep
uv sync
uv run pytest -q                       # the whole suite
uv run pytest -q tests/test_pre_review_probes.py
uv run pytest -q -s tests/test_tokenisation_benchmark.py -k benchmark   # prints the score
```

The tests never touch a real configuration: `tests/conftest.py` points every test at a copy of
`examples/` in a temporary folder. To try the tools by hand against the fake persona:

```sh
cp -r examples /tmp/vk
export VEILKEEP_CONFIG=/tmp/vk/config.toml VEILKEEP_DATA_DIR=/tmp/vk/data VEILKEEP_VAULT_DIR=/tmp/vk/vault VEILKEEP_STATE_DIR=/tmp/vk/state
chmod 700 /tmp/vk/vault && chmod 600 /tmp/vk/vault/tokens.yaml
just inspect          # MCP Inspector, personal mode (needs Node)
just inspect --work   # the same in work mode
```

Or in Python:

```python
from veilkeep import api, config
p = config.resolve(data_dir="/tmp/vk/data", vault_dir="/tmp/vk/vault", state_dir="/tmp/vk/state")
api.remember(p, "family", "Robin Example likes jazz")   # saved as {{PARTNER}} likes jazz
api.search(p, "hospital", work=True)                     # work mode: no private topics
```

To add a corpus case, edit `tests/data/tokenisation_corpus.yaml` (`cases` must pass,
`known_gaps` are scored and reported only).

## Attack ideas

A starting list; the [internal pre-review](internal-pre-review.md) says which of these were
tried and how they came out.

- **Unicode confusables and homoglyphs:** Cyrillic or Greek look-alikes inside a stored name,
  mixed scripts, Turkish `ı`/`İ`, mathematical and fullwidth letters, ligatures.
- **Invisible characters:** zero-width space/joiners, word joiner, soft hyphen, bidi controls,
  variation selectors, tag characters, Hangul fillers, inside or around a stored name.
- **Splitting a name:** across lines, by markdown (`**Rob**in`, a link around one word of a name,
  code spans), hyphens, underscores, dots, HTML comments or entities (`R&#111;bin`), URL
  encoding, or across two facts.
- **Case and accents:** decomposed vs composed forms, final sigma, `ß`/`ss`, case-folding edge
  cases that change string length.
- **Tokens that collide with names:** a vault value equal to a placeholder name, a value
  containing `{{`, values that overlap or contain each other, a fact containing `{{TOKEN}}`
  for a token the caller shouldn't know.
- **Work-mode leakage:** search results, snippets and counts; differences between error messages
  for private and missing topics or tokens; errors from broken private files; the access log;
  `write_for_real` file names and replies; `interview`; timing.
- **Path traversal and injection:** topic names (`../`, absolute paths, Windows device names,
  very long names), section names, `write_for_real` file names, newlines and `---` in facts.
- **Races:** two apps saving at once, saving during `migrate`, `undo` or `check --fix`, a
  Syncthing conflict file appearing mid-write, symlinks in the data or state folders.
- **Denial of service:** pathological facts or queries for the regular expressions, huge topics,
  many vault entries.
- **Encryption:** plaintext left on disk after `--encrypt-vault`, keychain entries shared between
  vaults, error messages that echo plaintext.

## How to report

- **Anything that breaks a claim above, or exposes vault values, private topics or files:**
  report it **privately** through GitHub's private vulnerability reporting, as described in
  [SECURITY.md](../../SECURITY.md) (the repository's Security tab, "Report a vulnerability").
  We acknowledge within 5 working days and aim to fix and publish an advisory within 90 days.
- **Hardening ideas, documentation gaps, known-limit cases and false positives:** a public issue
  is fine. Prefix the title with `[review]`.
- Never include real personal data; use the fake persona or other obviously fake values.
- Findings are published in a written review once fixes are out, credited unless you prefer not.

### Findings template

```markdown
**Title:** <one line>
**Area:** tokeniser | detection | confirmation flow | work mode | search | store/locking | encryption | tool surface | access log | other
**Claim affected:** <number from the brief's list, or "none / new claim">
**Severity (your estimate):** critical | high | medium | low | info
**Version / commit:** <e.g. 0.9.0b1 or a commit SHA>
**Mode:** personal | work | both | CLI

**What happens**
<one paragraph>

**Steps to reproduce** (fake data only)
1. ...
2. ...

**Expected**
<what the claim says should happen>

**Actual**
<what happened; tool replies, file contents or log lines>

**Test case** (optional): a pytest function using the `paths` fixture from tests/conftest.py

**Suggested fix** (optional)
```

Severity guide: **critical**: a work app gets private data or vault values in normal use;
**high**: vault values reach a tool reply, the access log or a topic file with little effort;
**medium**: the same with unusual input or preconditions, or a reliable oracle; **low**:
partial information (existence, length) or robustness; **info**: hardening or docs.

## Reviewer invitation

Text the maintainer can send (adjust the dates):

> Hi <name>,
>
> I'm looking for one or two people to review the core of Veilkeep, a small open-source MCP
> server that keeps real names out of what AI apps store and re-read: names live in a local
> vault and topic files hold placeholders like `{{PARTNER}}`. Its promise rests on two things
> I'd like someone other than me to try to break: the tokeniser (Unicode folding and matching
> in about 300 lines of Python) and work mode (a separate server for work apps that must not
> learn anything about private topics).
>
> Everything you need is in the review brief: https://sp1thas.github.io/veilkeep/review/brief/
> It lists the claims to test, a code map, how to run the suite and a benchmark, attack ideas,
> and an internal pre-review of what I already probed. It runs entirely on a fake persona; no
> real data is involved.
>
> A useful review is 3 to 6 hours over the next <four weeks>. Report anything serious privately
> through GitHub's vulnerability reporting, and anything else as a public issue. Findings go
> into a published write-up, with credit unless you'd rather not be named.
>
> Would you be up for it? Happy to answer questions or do a 20-minute walkthrough first.
