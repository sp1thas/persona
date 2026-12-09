# Security and privacy

Veilkeep reduces how much of your real identity is stored with and re-sent to AI apps,
and keeps private topics away from work tools. It is **pseudonymization, not
anonymization**: a detailed profile can still point to you through combinations of
facts, even without names. [Honest limits](limits.md) shows, with examples, what the AI
vendor still sees.

## What is protected

| Risk | How |
|---|---|
| Known real names stored in topic files | Every save replaces them with placeholders; `veilkeep check` finds hand-typed ones, `--fix` replaces them |
| Real names re-sent to models later | Apps read placeholders; real values are filled in on your machine by `write_for_real`, which returns only a location |
| Work tools seeing private topics | Apps connected with `--work` run a separate `veilkeep-work-mcp` process that is work mode by construction (no flag to turn it off), drops private topics and non-`work` vault entries as soon as it parses them, and answers for a private topic exactly as for one that doesn't exist. `write_for_real` fills only vault tokens marked `work: true` |
| A work app probing the vault for private names | In work mode only `work: true` vault entries are visible: private values are not matched, error messages are identical for private and non-existent tokens, and work apps can't add names |
| Filled text lingering in the clipboard | Cleared after 60 seconds unless you copied something else (`VEILKEEP_CLIPBOARD_CLEAR_SECONDS`) |
| A model switching itself to personal mode | The mode is set in the app's config by `veilkeep connect`, not by anything the model says |
| Not knowing what was read or written | `state/access.jsonl` logs every tool call on each device (rotated by size, see `veilkeep log`); `state/changes.jsonl` records every change to a topic, which `veilkeep undo` can revert |
| Personal data committed to this repo | Data folders can't be inside a git repo; the pre-commit hook blocks real vault values and fails closed when a vault is configured but unreadable. `git commit --no-verify` skips a local hook, so also run the CI check below |
| Half-written files spreading through sync | Every write goes to a temp file first, then is renamed |

## What is not protected

- **What you type in a chat.** If you say "Maria moved to Lyon", the app's vendor sees
  "Maria". Placeholders protect what is stored and re-sent later, not your message. The
  same goes for the real values a model writes into tool calls (`new_names`, `keep`, search
  queries). See [Honest limits](limits.md).
- **New names the app doesn't flag.** Only names in the vault are replaced automatically.
  If an app saves a new name without passing it in `new_names`, it stays in the file
  until you notice it. Review saves now and then.
- **The vault is plaintext by default.** Anyone or anything with access to your user account
  on a device that syncs it can read it. Disk encryption, `600` permissions, syncing it to
  fewer devices and [vault encryption](#vault-encryption-optional) reduce the exposure; they
  don't remove it.
- **Windows file permissions.** On macOS and Linux Veilkeep creates the vault, topic files
  (`core.md`, `topics/*.md`), outbox, access log and config file owner-only (`600`) and their
  folders (vault, data, `topics/`, state, backups, outbox) `700`, with no moment where they are
  more open (files are created with their final mode, not changed afterwards). Topic files
  written by older versions keep their old mode until the next save: `veilkeep check` reports
  them, `veilkeep check --fix` makes them owner-only, and `veilkeep doctor` warns. See
  [Windows](#windows) for what you get there instead.
- **Apps with shell or file access** can read any file you can, including the vault.
  The instructions tell them not to; Claude Code's `permissions.deny` can block its Read
  tool (see setup). Shell commands are not blocked.
- **No approval before saving, unless you turn it on.** By default a wrong fact lands first and
  is fixed afterwards (`veilkeep undo`, or Syncthing versioning). With `review_saves = true` in
  `config.toml` saves from apps wait in `To review` until you accept them with `veilkeep review`.
  Queued facts are still in the topic file, so apps can read them before you decide.
- **The change log holds topic text.** `state/changes.jsonl` keeps every earlier version of
  each changed topic (tokenised, like the topic files, never vault values), so a fact you
  forget stays in that log on the device where it was changed. It is owner-only and never
  synced; delete it to drop the history.
- **Exports.** `veilkeep export` writes owner-only files, but what happens to the folder or
  archive afterwards is up to you. `--with-vault` puts every real value in it, in plaintext (or, with vault encryption on, the
  still-encrypted `tokens.yaml.age`).
- **Facts that identify you in combination** ("the only beekeeper-turned-actuary in a
  small coastal town"). Keep such details vague.
- **Vendor retention.** Whatever an app reads is subject to its vendor's data policy.
  Connect personal-mode apps only to accounts whose terms you accept, and keep personal
  topics out of work accounts your employer administers.

## Vault encryption (optional)

`veilkeep init --encrypt-vault` (needs the `veilkeep[encrypt]` extra) stores the vault as
`tokens.yaml.age`, encrypted with [age](https://age-encryption.org) (X25519, via `pyrage`), and
keeps the key in the OS keychain (via `keyring`), one entry per vault folder. Setup is in
[setup](setup.md#encrypting-the-vault-optional).

What it protects:

- **Copies of the vault at rest outside your logged-in session**: a stolen or lost disk without
  full-disk encryption, a copy left on a USB stick or an old machine.
- **Sync providers and relays**: what Syncthing (or any cloud folder) stores or forwards is
  ciphertext; a peer or provider without the key learns only the file size.
- **Backups**: Time Machine, cloud backups and Syncthing versions of `tokens.yaml.age` are
  ciphertext (older plaintext versions made before you turned it on are not; remove them).
- **Casual file access**: a tool or app that reads files in the vault folder without asking the
  keychain sees ciphertext.

What it does not protect:

- **A compromised logged-in session.** Malware or an AI app with shell access running as you can
  ask the keychain for the key (macOS may prompt; Linux Secret Service and Windows Credential
  Manager usually don't) or run `veilkeep` itself. Encryption at rest is not a sandbox.
- **Decrypted values in memory.** The MCP server, `check` and the guard decrypt the vault into
  memory to tokenize and fill; anything that can read that process's memory or a crash dump can
  read the values. Filled text still goes to the clipboard or the outbox in plaintext.
- **What AI vendors see.** Encryption changes nothing about the context around placeholders,
  what you type in a chat, or vendor retention (see above).
- **The key itself.** Whoever has the printed key and a copy of the vault can read it; losing
  every copy of the key loses the vault. Store it in a password manager.
- **Topic files.** Only the vault is encrypted; `core.md` and topics stay plaintext (they hold
  placeholders, not names, but see "Facts that identify you in combination").

## Windows

Windows has no POSIX permission bits: the `chmod` calls Veilkeep makes do nothing there, and it
does not set or read Windows ACLs. What that means in practice:

- **What protects your files.** New files inherit the access rules (ACL) of the folder they are
  created in. Under your user profile (`C:\Users\<you>`, which includes the default
  `%USERPROFILE%\veilkeep\…` folders and `%LOCALAPPDATA%`), Windows normally grants access only to
  you, SYSTEM and administrators. Outside it (for example `C:\veilkeep` or a second drive), other
  accounts on the PC can often read them.
- **What `veilkeep check` verifies on Windows.** It says explicitly that file permissions are
  not verified (neither the vault's nor the topic files' and data folder's; `check --fix` and
  `doctor` don't change or report them either), then checks the vault's location: it warns if the vault is outside your user
  profile, or inside OneDrive (which would upload the plaintext vault).
- **What it does not do.** Veilkeep doesn't tighten ACLs (changing inheritance with `icacls` can
  lock out backup or sync tools, and can't be tested reliably across Windows editions and
  languages). If you need more, remove inherited access yourself, for example
  `icacls "%USERPROFILE%\veilkeep\vault" /inheritance:r /grant:r "%USERNAME%:(OI)(CI)F"`.
- **Same as everywhere else.** The vault is plaintext unless you encrypt it: turn on BitLocker (or device encryption),
  and keep it out of OneDrive and other cloud folders.

## Review

The tokeniser and work mode are open for outside review: the [review brief](review/brief.md)
gives scope, the claims to test, a code map and how to report findings. The
[internal pre-review](review/internal-pre-review.md) records what was probed before that, and
what was fixed or filed. Report vulnerabilities privately, as described in
[SECURITY.md](../SECURITY.md).

## Recommendations

1. Turn on full-disk encryption (FileVault, LUKS, BitLocker) on every device that syncs the vault.
   If the vault goes through a sync provider or into backups, consider `veilkeep init --encrypt-vault` too.
2. Connect work tools with `--work`.
3. Run `veilkeep check` weekly, or after editing files by hand.
4. Turn off apps' own memory features for personal topics, so facts live in one place.
5. Look at the access log occasionally: `veilkeep log` (for example `veilkeep log --mode work --since 2026-11-01`).

## Guarding a repo with a CI check

`python -m veilkeep.guard --all --strict --vault-file FILE` checks every tracked file (binary
files included) for real vault values, a committed `tokens.yaml` (or `tokens.yaml.age`) and Syncthing conflict files,
and exits non-zero on any of them. `templates/github/veilkeep-guard.yml` is a ready-made GitHub
Actions workflow: copy it to `.github/workflows/` in a repo that must never hold real names,
and store the content of your `tokens.yaml` as the repository secret `VEILKEEP_VAULT` (without
it only the structural checks run). Limits: a local hook can be bypassed with `--no-verify`,
and with no vault available the guard can only warn (or fail under `--strict`).

## What work mode guarantees, and what it doesn't

Guaranteed (tested over a real stdio round trip with the work server): through any of the five
tools, a work app cannot read, list, probe for, change or fill private topics and vault values.
The work server is its own command, so the app's config has no personal-mode command to switch to,
and it never holds private topics or non-`work` vault entries in memory after loading.

Not guaranteed: protection against anything that can read the files directly. Topic files and
`tokens.yaml` are plaintext on disk and every process running as you can open them; an AI app
with its own file or shell access (Claude Code, Cursor agents) can bypass the server. Use a
separate OS account, a container, or keep the data folders out of reach of that app if you need
that. Two small leaks remain: a work app can tell that a private topic name is taken when it
tries to create a topic with that name, and the private files are still read (then discarded) by
the work process while it loads.
