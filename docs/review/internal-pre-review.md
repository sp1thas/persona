# Internal pre-review

Before the [external review](brief.md), the maintainers probed the tokeniser and work mode
against the attack ideas in the brief. This page lists every probe, what happened and how
serious it was. It is not a substitute for the external review: the people who wrote the code
also wrote these probes.

- **Date:** 2026-12, against the code after data format 2 was frozen (0.9.0b1 plus the fixes below).
- **Method:** each probe is a pytest test in
  [`tests/test_pre_review_probes.py`](../../tests/test_pre_review_probes.py), run against a copy
  of the fake persona in a temporary folder. Probes that found a problem now test the fix; probes
  for known limits assert the limit, so fixing one shows up as a test to update.
- **Severity:** as in the brief's [findings template](brief.md#findings-template): critical,
  high, medium, low, info.

## Summary

| | Count |
|---|---|
| Probes | 21 |
| Held already | 10 |
| Found a problem, fixed in this change | 7 (1 high, 3 medium, 3 low) |
| Known limits, documented | 4 |
| Filed for later | 3 issues ([#91](https://github.com/sp1thas/veilkeep/issues/91), [#92](https://github.com/sp1thas/veilkeep/issues/92), [#93](https://github.com/sp1thas/veilkeep/issues/93)) |

No probe let a work app read private topic text or a vault value in normal use.

## Fixed in this change

| # | Finding | Severity | Fix |
|---|---|---|---|
| P1, P3, P5 | **Invisible characters inside a stored name defeated tokenising.** `Rob​in Example` (zero-width space), or the same with a soft hyphen, word joiner, zero-width joiner, BOM, bidi mark or variation selector, was saved in the clear, and `veilkeep check` did not find it in hand-edited files. | High | `_fold` now skips invisible formatting characters (Unicode category Cf, variation selectors, the combining grapheme joiner). Text containing them is matched twice, once with them dropped and once with them read as a space, so `Hi​Robin Example` still matches. `leaks` (and so `check`) uses the same matching. |
| P4 | **Invisible characters hid unstored names from detection.** `Jo​hn Do​e` split into fragments that did not look like a name, so the fact was saved without confirmation. | Medium | `detect.find` strips invisible characters first and reports the visible form (`John Doe`); `keep=["John Doe"]` confirms it. |
| P15 | **Vault syntax errors quoted the vault.** A typo in `tokens.yaml` produced an error that PyYAML illustrates with the offending line, i.e. a real value, and every tool returned that message to the app (personal and work mode) and wrote it to `access.jsonl`. | Medium | Errors now give the problem and the line and column only (`store.yaml_position`). |
| P14 | **Broken private topics surfaced in work mode.** A private topic in a newer data format made every work-mode `read_persona` and `search` fail with an error naming the file (so the private topic's name); invalid front-matter in any topic returned the quoted line, possibly holding a name. | Medium | Privacy is decided before the format check (`store.load_visible`), so work apps skip private topics whatever their state; front-matter errors give a position only. |
| P8 | **Names joined by punctuation or markdown were missed.** `Robin-Example`, `robin.example@…`, `Robin_Example` and `**Robin** Example` were saved in the clear. Detection caught most of them, but not at the start of a sentence. | Low | The words of a stored value may now be separated by whitespace, `-`, `_`, `.`, `*` or `~`. |
| P12 | **Placeholder-shaped vault values.** `new_names={"SISTER": "{{PARTNER}}"}` was accepted; from then on every save rewrote `{{PARTNER}}` to `{{SISTER}}`, and `write_for_real` filled in the literal text `{{PARTNER}}`. | Low | `Vault.add` refuses values containing `{{` or `}}`. |
| P18 | **Overlong and reserved topic names.** A topic name over the file system's limit raised an unhandled `OSError` (with the data folder's path) instead of a clear refusal; `con`, `nul`, `com1` ... are device names on Windows. | Low | `topic_name` refuses names over 100 characters and Windows device names. |

Also changed: tokenising folds the text once per save instead of once per vault entry (a
500-entry vault and a 2,000-character fact went from about 1.1 s to 0.04 s; P21).

## Held already

| # | Probe | Result |
|---|---|---|
| P2 | An invisible character *between* words (`Hi​Robin Example`) | Matched before and after the fix |
| P6 | Fullwidth (`Ｒｏｂｉｎ`), mathematical bold (`𝐑𝐨𝐛𝐢𝐧`), all-caps, lowercase | Tokenised (compatibility decomposition and case folding) |
| P9 | A name split across lines, or with a no-break space | Tokenised; `remember` also collapses whitespace |
| P10 | Turkish dotted `İ`, final sigma, `ß`/`ss`, composed vs decomposed | Tokenised (existing Unicode tests cover Greek) |
| P13 | A vault value that spells a placeholder name (`PET: Partner`) | Never rewrites `{{PARTNER}}`: matches next to `{` or `}` are excluded |
| P16 | Work-mode `search` for private facts, private values (`Robin Example`), placeholder names | Only public topics are searched; private values are not in the work vault; `topic=` a private topic gives the same error as a missing one |
| P17 | Access log after remember (with `new_names`), search, `write_for_real` and a failing `correct` | No vault values, queries or fact text in `access.jsonl` |
| P18 | Path traversal in topic names (`../../etc/passwd`, `..\\`, absolute paths) and `write_for_real` file names | Topic names are reduced to `[a-z0-9-]`; outbox names to `[A-Za-z0-9._-]` with leading dots stripped; nothing leaves its folder |
| P19 | Newlines, `---` and `## ` in facts; markup in section names | Facts are one line; section names lose markup characters; no headings or front-matter can be injected |
| P20, P21 | Locking of `remember`/`correct` (vault and topic in one cycle); regular expressions on pathological 2,000-character facts; 500-entry vault | One lock per cycle; every case under a second (most in milliseconds); the existing two-process test (`test_concurrency.py`) loses no facts |

## Known limits (documented in [Honest limits](../limits.md))

| # | Probe | Result | Severity |
|---|---|---|---|
| P7 | Cyrillic look-alike letter in a stored name (`Rоbin Example`) | Not tokenised. Detection flags it mid-sentence or as two capitalised words, but not as a single word at the start of a sentence. Filed as [#91](https://github.com/sp1thas/veilkeep/issues/91). **Fixed since** (#91): look-alike letters from another alphabet are matched, and detection flags a word that mixes alphabets anywhere | Low |
| P9 | Markup *inside* a word (`Rob**in** Example`), HTML entities (`R&#111;bin`), percent-encoding, a markdown link around one word of the name | Not tokenised; in every case tried, detection flags the remaining capitalised word, so the fact is refused until confirmed | Info |
| P10 | Turkish dotless `ı` (`ıstanbul` for `Istanbul`) | Not matched: a different letter. **Fixed since** (#91): `ı` passes for `i` | Info |
| P11 | An unstored name written in lowercase (`dinner with jane roe`) | Not flagged: detection looks for capitalised words | Info (heuristic by design) |

Other limits already documented are unchanged: inflected forms and nicknames, values under three
characters, common-word values, and the two work-mode leaks in
[Security and privacy](../security.md#what-work-mode-guarantees-and-what-it-doesnt).

## Filed for later

- [#91](https://github.com/sp1thas/veilkeep/issues/91): match look-alike letters (Unicode
  confusables, UTS #39) when tokenising. Low. Fixed: a pruned confusables table (Latin, Greek,
  Cyrillic and Armenian single letters, matched only across alphabets) is applied after
  folding; `tokenize`, `leaks` (so `check`) and `match` use it. The probes in
  `test_pre_review_probes.py` now assert the fix; what remains is in
  [Honest limits](../limits.md).
- [#92](https://github.com/sp1thas/veilkeep/issues/92): `veilkeep migrate` ran without the
  write lock, so a save from an app during a migration could interleave with it. Low (a short,
  user-started window; old-format files are refused until migrated). Fixed: the whole migration
  (backup, steps, final `check --fix`) now holds one write lock, a racing save waits for it
  (`tests/test_migrate_lock.py`), and `undo` no longer reverts migration changes.
- [#93](https://github.com/sp1thas/veilkeep/issues/93): topic files and the data folder are
  created with the umask's permissions (usually readable by other local users), unlike the vault
  and logs. Low; needs a decision because Syncthing syncs permission bits. Fixed (decision:
  owner-only): topic files are written `0600` and the data folder and `topics/` `0700` on every
  save, by `init` and by `migrate`; `check` reports looser ones, `check --fix` tightens them and
  `doctor` warns (`tests/test_permissions.py`). Syncthing carrying the owner-only bits to other
  devices is intended (`docs/setup.md`). Not checked on Windows.

## Reviewed without findings

- `encryption.py`: the key lives in the OS keychain, one entry per vault folder; the ciphertext is
  written atomically with mode `0600`; enabling encryption checks the encrypted copy reads back
  identically before removing the plaintext. Error messages name files, not contents.
- `server.py`: tool replies carry placeholders, file locations and counts. `write_for_real`'s
  reply does not include the filled text or its length (`chars` is logged locally only).
- `accesslog.py`: rotation runs under its own lock; records hold tool names, topics, counts and
  error messages (which, after P14 and P15, no longer quote files).
