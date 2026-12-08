# Compatibility promise

Your topics and your vault are meant to outlive any one version of Veilkeep, and any one AI
app. This page says what Veilkeep keeps stable, starting with **1.0**, and what it doesn't.
The files themselves are described in [Data format and versions](format.md).

Until 1.0 (the 0.9 betas and release candidates) the same rules are followed as far as
possible, but a change may still be made if the beta shows it is needed. Any such change
comes with a migration and a CHANGELOG entry.

## Your data: topic files and the vault

This covers `core.md`, `topics/*.md` and `tokens.yaml` / `tokens.yaml.age`, as described in
[the format reference](format.md): front-matter keys, sections and facts, the `## To review`
queue, the placeholder syntax `{{NAME}}`, and the vault's short and long forms with `value`,
`work` and `note`.

1. **Older formats keep working.** Every Veilkeep from 1.0 on reads every older data format,
   back to the first layout from before the marker existed. Files without a marker are
   format 2 and load as they are. Where a file has to be converted, `veilkeep migrate`
   converts it, after backing up the data folder and the vault.
2. **The format changes only with a migration.** A new format number is introduced only
   together with a migration step from the previous one, a test that the previous format's
   files still load, and a CHANGELOG entry that names the new format. Upgrading never
   requires editing your files by hand.
3. **Newer formats are refused, not misread.** If a file was written by a newer Veilkeep
   (for example on another device that upgraded first), an older Veilkeep doesn't read or
   change it. It stops with a message naming the file and its format and asks you to upgrade
   that device. Nothing is changed.
4. **Your additions are kept.** Front-matter keys, vault keys, text between facts and
   headings Veilkeep doesn't use are left in place when Veilkeep rewrites a file. Comments in
   the vault are the exception: the vault is rewritten from its entries.
5. **Plain files stay plain.** Topic files stay markdown you can read and edit with any
   editor, and the plaintext vault stays YAML. Encryption of the vault stays optional.

## What apps rely on: the MCP interface

Within one major version (all of 1.x):

- The tools `read_persona`, `search`, `remember`, `correct` and `write_for_real`, and the
  `interview` prompt, keep their names.
- Their parameters keep their names and meaning. New parameters are optional, so an app
  that worked with 1.0 keeps working.
- `write_for_real` never returns real values to the app, and work apps (`veilkeep-mcp
  --work`) never see private topics or vault entries without `work: true`.

The wording of tool descriptions, instructions and replies may change: it is written for
the model, not parsed by programs. Removing or renaming a tool or parameter waits for the
next major version and is announced in the CHANGELOG first.

## Commands

The commands listed in the README (`init`, `connect`, `disconnect`, `check`, `doctor`,
`serve`, `migrate`, `export`, `undo`, `review`, `log`) and their options keep working within
a major version. An option that is going away is deprecated first and still works for at
least one minor release, with a notice when used. `veilkeep check` exits non-zero when it
finds a problem.

## Not covered

These can change in any release, with a CHANGELOG note when the change is visible:

- **Per-device files**: the fields of the access log (`access.jsonl`), the change log used by
  `undo` (`changes.jsonl`), the layout of the state folder and backups. A newer Veilkeep may
  ignore entries an older one wrote.
- **Command output**: the text, layout and order of what commands print. Don't parse it.
- **Wording**: tool descriptions, server instructions, error messages and the interview text.
- **Python modules**: everything under `veilkeep.*` is internal. Veilkeep is a command-line
  tool and an MCP server, not a library.
- **Matching details**: which spellings a stored value is found in, and which details the
  leak check flags. These get better over time (see [Honest limits](limits.md)).
- **Supported platforms and dependencies**: Python versions, app registrations in `connect`,
  and optional extras follow their upstream support.

## How it is enforced

- `tests/data/format/` holds a complete set of files for every format, written by the
  version that introduced it. The test suite checks that every set still loads (migrating
  first where needed), that current files are written back byte for byte, and that the
  version stated in [the format reference](format.md) is the one the code writes.
- A format change without a new fixture fails the tests.
