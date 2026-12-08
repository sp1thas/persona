# Data format and versions

Every data file says which version of the data format it uses, so a newer Veilkeep can
upgrade old files safely and an older Veilkeep never misreads files written by a newer one
(for example on another device that upgraded first).

The current format is **2**.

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

### Adding a format (for contributors)

1. Bump `store.FORMAT_VERSION`. Leave `store.BASELINE_FORMAT` at 2: unmarked files stay format 2.
2. Add a function to `migrate.STEPS` keyed by the old version. Steps run inside
   `store.migrating_to(N + 1)`, so `store.load`, `store.save` and `Vault` work on the older
   files and write marker N+1. A step must rewrite every file it versions.
3. Test the step on its own and as part of a chain from format 1, and update this page.
