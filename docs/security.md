# Security and privacy

Veilkeep reduces how much of your real identity is stored with and re-sent to AI apps,
and keeps private topics away from work tools. It is **pseudonymization, not
anonymization**: a detailed profile can still point to you through combinations of
facts, even without names.

## What is protected

| Risk | How |
|---|---|
| Known real names stored in topic files | Every save replaces them with placeholders; `veilkeep check` finds hand-typed ones, `--fix` replaces them |
| Real names re-sent to models later | Apps read placeholders; real values are filled in on your machine by `write_for_real`, which returns only a location |
| Work tools seeing private topics | Apps connected with `--work` can't read or write private topics, and `write_for_real` fills only vault tokens marked `work: true` |
| A work app probing the vault for private names | In work mode only `work: true` vault entries are visible: private values are not matched, error messages are identical for private and non-existent tokens, and work apps can't add names |
| Filled text lingering in the clipboard | Cleared after 60 seconds unless you copied something else (`VEILKEEP_CLIPBOARD_CLEAR_SECONDS`) |
| A model switching itself to personal mode | The mode is set in the app's config by `veilkeep connect`, not by anything the model says |
| Not knowing what was read or written | `state/access.jsonl` logs every tool call on each device |
| Personal data committed to this repo | Data folders can't be inside a git repo; the pre-commit hook blocks real vault values and fails closed when a vault is configured but unreadable. `git commit --no-verify` skips a local hook, so also run the CI check below |
| Half-written files spreading through sync | Every write goes to a temp file first, then is renamed |

## What is not protected

- **What you type in a chat.** If you say "Maria moved to Lyon", the app's vendor sees
  "Maria". Placeholders protect what is stored and re-sent later, not your message.
- **New names the app doesn't flag.** Only names in the vault are replaced automatically.
  If an app saves a new name without passing it in `new_names`, it stays in the file
  until you notice it. Review saves now and then.
- **The vault is plaintext.** Anyone or anything with access to your user account on a
  device that syncs it can read it. Disk encryption, `600` permissions and syncing it to
  fewer devices reduce the exposure; they don't remove it.
- **Windows file permissions.** On macOS and Linux persona creates the vault, outbox, access
  log and config file owner-only (`600`) and their folders `700`, with no moment where they
  are more open (files are created with their final mode, not changed afterwards). Windows
  has no such permission bits, so persona cannot restrict those files there; they inherit
  the permissions of the folder they live in. Keep them under your user profile.
- **Apps with shell or file access** can read any file you can, including the vault.
  The instructions tell them not to; Claude Code's `permissions.deny` can block its Read
  tool (see setup). Shell commands are not blocked.
- **No approval before saving.** A wrong fact lands first and is fixed afterwards.
  Syncthing versioning lets you restore earlier versions.
- **Facts that identify you in combination** ("the only beekeeper-turned-actuary in a
  small coastal town"). Keep such details vague.
- **Vendor retention.** Whatever an app reads is subject to its vendor's data policy.
  Connect personal-mode apps only to accounts whose terms you accept, and keep personal
  topics out of work accounts your employer administers.

## Recommendations

1. Turn on full-disk encryption on every device that syncs the vault.
2. Connect work tools with `--work`.
3. Run `veilkeep check` weekly, or after editing files by hand.
4. Turn off apps' own memory features for personal topics, so facts live in one place.
5. Look at `state/access.jsonl` occasionally.

## Guarding a repo with a CI check

`python -m veilkeep.guard --all --strict --vault-file FILE` checks every tracked file (binary
files included) for real vault values, a committed `tokens.yaml` and Syncthing conflict files,
and exits non-zero on any of them. `templates/github/veilkeep-guard.yml` is a ready-made GitHub
Actions workflow: copy it to `.github/workflows/` in a repo that must never hold real names,
and store the content of your `tokens.yaml` as the repository secret `VEILKEEP_VAULT` (without
it only the structural checks run). Limits: a local hook can be bypassed with `--no-verify`,
and with no vault available the guard can only warn (or fail under `--strict`).
