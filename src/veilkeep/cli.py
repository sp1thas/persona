"""persona: one personal context for all your AI apps.

  veilkeep init [-y] [--data-dir PATH --vault-dir PATH]  set up (asks for folders; safe to re-run)
  veilkeep init --encrypt-vault [--identity-file F]  encrypt the vault (optional extra veilkeep[encrypt])
  veilkeep connect APP|--all [--work]              connect an AI app, or every installed one
  veilkeep disconnect APP|--all                    remove Veilkeep from an app (keeps a .bak)
  veilkeep check [--fix]                           find real names in files, conflicts, loose ends
  veilkeep doctor                                  is the install healthy? (with a fix for each problem)
  veilkeep serve [--work]                          run the MCP server (what apps launch)
  veilkeep export DEST [--with-vault]              copy all topics (tokenised) to a folder or .zip
  veilkeep undo [TOPIC] [--list] [--force]         put a topic back to its state before the last change
  veilkeep review [accept|reject] [N ...] [--all]  facts waiting in 'To review' (review_saves = true)
  veilkeep log [--tool T] [--since D] [--until D]  the access log of this device, filtered
  veilkeep --version
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from veilkeep import (
    __version__,
    accesslog,
    check,
    config,
    connect,
    doctor,
    encryption,
    export,
    history,
    migrate,
    review,
    scaffold,
    server,
)
from veilkeep.store import VeilkeepError


def _paths(args, *, require_existing: bool = True) -> config.Paths:
    return config.resolve(
        data_dir=args.data_dir,
        vault_dir=args.vault_dir,
        state_dir=args.state_dir,
        config_file=args.config,
        require_existing=require_existing,
    )


def _where(paths: config.Paths) -> str:
    def line(label, path):
        return f"{label}: {path if path is not None else '(not set)'}"

    return "\n".join([line("Data ", paths.data_dir), line("Vault", paths.vault_dir), f"State: {paths.state_dir}"])


# Suggested by `init` only; config resolution itself has no default data folder.
DEFAULT_DATA_DIR = "~/veilkeep/data"
DEFAULT_VAULT_DIR = "~/veilkeep/vault"
SYNC_TIP = "Tip: to use Veilkeep on more devices, sync both folders (Syncthing works well); see docs/setup.md."


def _already_configured(args) -> bool:
    cfg = config.read_config(config.config_path(args.config))
    return bool(config._env(config.ENV_DATA) or cfg.get("data_dir"))


def _ask(label: str, default: str) -> str:
    try:
        answer = input(f"{label} [{default}]: ").strip()
    except EOFError:
        answer = ""
    return answer or default


def _choose_folders(args) -> None:
    """Fill in data and vault folders on a first run: ask in a terminal, else take the defaults."""
    if args.yes or not sys.stdin.isatty():
        args.data_dir, args.vault_dir = DEFAULT_DATA_DIR, DEFAULT_VAULT_DIR
        return
    print("Where should Veilkeep keep your files? Press Enter to accept a default.")
    args.data_dir = _ask("Data folder (core.md and topics)", DEFAULT_DATA_DIR)
    args.vault_dir = _ask("Vault folder (real values behind placeholders)", DEFAULT_VAULT_DIR)


def cmd_init(args):
    if not (args.data_dir or args.vault_dir or args.state_dir) and not _already_configured(args):
        _choose_folders(args)
    if args.data_dir or args.vault_dir or args.state_dir:
        # Validate everything before saving anything.
        for key in ("data_dir", "vault_dir"):
            if getattr(args, key):
                config.check_location(key, config._expand(getattr(args, key)), require_existing=False)
        config.check_separate(config._expand(args.data_dir), config._expand(args.vault_dir))
        config.write_config(
            config.config_path(args.config),
            data_dir=config._expand(args.data_dir),
            vault_dir=config._expand(args.vault_dir),
            state_dir=config._expand(args.state_dir),
        )
    paths = _paths(args, require_existing=False)
    topics = [t.strip() for t in args.topics.split(",") if t.strip()] if args.topics else None
    created = scaffold.init(paths, topics)
    print(_where(paths))
    print(f"Config: {paths.config_file}")
    print(f"Created {len(created)} file(s)." if created else "Nothing to create; everything was already there.")
    if not any(p and config.in_syncthing(p) for p in (paths.data_dir, paths.vault_dir)):
        print(SYNC_TIP)
    if migrate.needs_migration(paths):
        print("Old-format data found: run `veilkeep migrate`.")
    _vault_encryption(args, paths)
    print("Next: veilkeep connect claude-code   (or claude-desktop, cursor --work, codex)")


def _vault_encryption(args, paths: config.Paths) -> None:
    """`init --encrypt-vault [--identity-file F]` / `init --decrypt-vault`."""
    if args.identity_file and not args.encrypt_vault:
        raise ValueError("--identity-file goes with --encrypt-vault")
    if args.decrypt_vault:
        result = encryption.disable(paths)
        print(f"Vault decrypted: {result['vault']} (plaintext again).")
        print(f"The key stays in the OS keychain ({encryption.KEYCHAIN_SERVICE} / {result['keychain_entry']}); "
              "old encrypted copies still need it.")
    elif args.encrypt_vault:
        result = encryption.enable(paths, Path(args.identity_file).expanduser() if args.identity_file else None)
        if result["encrypted"]:
            print(f"Vault encrypted: {result['vault']}. The plaintext tokens.yaml was removed.")
        else:
            print(f"Vault already encrypted: {result['vault']}. This device's keychain has a working key for it.")
        if result["generated"]:
            print("\nYour vault key (age identity), shown ONCE. Save it in a password manager now:")
            print(f"\n    {result['generated']}\n")
            print("Anyone with this key and a copy of the vault can read it. Without it, a lost keychain means a lost vault.")
            print("On another device: save it to a file, run `veilkeep init --encrypt-vault --identity-file FILE`, delete the file.")


def cmd_connect(args):
    if args.all == bool(args.app):
        raise ValueError(f"name one app ({', '.join(connect.APPS)}) or pass --all")
    if args.app:
        print(connect.connect(args.app, work=args.work, dry_run=args.dry_run))
        return
    result = connect.connect_all(work=args.work, dry_run=args.dry_run)
    print("\n\n".join(result["connected"]) if result["connected"] else "No app was connected.")
    if result["skipped"]:
        print(f"\nSkipped (not installed): {', '.join(result['skipped'])}")
    for failure in result["failed"]:
        print(f"error: {failure}", file=sys.stderr)
    if result["failed"]:
        raise SystemExit(1)


def cmd_disconnect(args):
    if args.all == bool(args.app):
        raise ValueError(f"name one app ({', '.join(connect.APPS)}) or pass --all")
    if args.app:
        print(connect.disconnect(args.app, dry_run=args.dry_run))
        return
    result = connect.disconnect_all(dry_run=args.dry_run)
    print("\n".join(result["disconnected"]) if result["disconnected"] else "No app was disconnected.")
    if result["skipped"]:
        print(f"\nSkipped (not installed): {', '.join(result['skipped'])}")
    for failure in result["failed"]:
        print(f"error: {failure}", file=sys.stderr)
    if result["failed"]:
        raise SystemExit(1)


def cmd_doctor(args):
    findings = doctor.doctor(_overrides(args))
    print(doctor.format_report(findings))
    if any(f.status == doctor.FAIL for f in findings):
        raise SystemExit(1)


def cmd_check(args):
    paths = _paths(args)
    result = check.check(paths, fix=args.fix)
    print(_where(paths) + "\n")
    print(check.format_report(result))
    if not result["ok"]:
        raise SystemExit(1)


def cmd_migrate(args):
    result = migrate.migrate(_paths(args))
    if not result["migrated"]:
        print("Nothing to migrate: the data is already in the current format.")
        return
    print(f"Migrated from data format {result['from_format']} to {result['to_format']}. Backup: {result['backup']}\n")
    for t in result["topics"]:
        print(f"  {t['topic']:<14} {'private' if t['private'] else 'public ':<8} {t['facts']} facts")
    if result["inbox_moved_to_review"]:
        print(f"\n{result['inbox_moved_to_review']} inbox item(s) moved to 'To review' sections.")
    for item in result["tokenized"] + result["skipped"]:
        print(f"  - {item}")
    if result["old_policy"]:
        print("\nOld per-app access (now: personal apps see everything, `--work` apps see public topics):")
        print(json.dumps(result["old_policy"], indent=2))


VAULT_EXPORT_WARNING = (
    "warning: this export contains the vault, i.e. the real names and details behind every placeholder, "
    "in plaintext. Keep it private (never sync, share or commit it) and delete it when you are done."
)


def cmd_export(args):
    paths = _paths(args)
    if args.with_vault:
        print(VAULT_EXPORT_WARNING, file=sys.stderr)
    result = export.export(paths, args.destination, with_vault=args.with_vault)
    extra = " and the vault (real values!)" if result["vault"] else "; the vault was not included"
    print(f"Exported {result['topics']} topic(s){extra} to {result['destination']}")


def cmd_undo(args):
    paths = _paths(args)
    if args.list:
        changes = history.undoable(paths, args.topic or "")
        if not changes:
            print("Nothing to undo on this device.")
            return
        print("Changes that can be undone on this device (newest last):")
        for entry in changes[-args.limit:]:
            print("  " + history.summary(entry))
        return
    result = history.undo(paths, args.topic or "", force=args.force)
    if result["removed_topic"]:
        print(f"Undid {result['source']} from {result['ts']}: {result['topic']} did not exist before, so it was removed "
              "(its text stays in the change log).")
    else:
        print(f"Undid {result['source']} from {result['ts']}: {result['topic']} is back to its previous version "
              f"({result['facts_before']} -> {result['facts_after']} facts).")


def cmd_review(args):
    paths = _paths(args)
    if args.action == "list":
        if args.numbers or args.all:
            raise ValueError("to decide, say `veilkeep review accept ...` or `veilkeep review reject ...`")
        queue = review.pending(paths)
        if not queue:
            print("Nothing is waiting for review.")
            return
        for entry in queue:
            print(f"{entry['n']:>3}. {entry['topic']} › {entry['section']}: {entry['text']}")
        print("\nAccept with `veilkeep review accept N ...` (or --all), reject with `veilkeep review reject N ...`.")
        return
    if bool(args.numbers) == args.all:
        raise ValueError("give the numbers of the facts (see `veilkeep review`) or --all")
    done = review.decide(paths, None if args.all else args.numbers, accept=args.action == "accept")
    for entry in done:
        print(f"  {entry['outcome']:<13} {entry['topic']} › {entry['section']}: {entry['text']}")


def cmd_log(args):
    paths = _paths(args)
    if args.limit < 0:
        raise ValueError("--limit must be 0 (everything) or more")
    found = accesslog.query(paths, args.tool, args.since or "", args.until or "", args.mode or "", args.limit)
    if args.json:
        for record in found:
            print(json.dumps(record, ensure_ascii=False))
        return
    if not found:
        print("No matching log entries." if accesslog.files(paths) else f"No access log yet in {paths.state_dir}.")
        return
    for record in found:
        print(accesslog.format_record(record))


def cmd_serve(args):
    server.main_with(_overrides(args), work=args.work)


def _overrides(args) -> dict:
    return {"data_dir": args.data_dir, "vault_dir": args.vault_dir, "state_dir": args.state_dir, "config_file": args.config}


def add_path_options(parser: argparse.ArgumentParser, *, nested: bool = False) -> None:
    # On a subcommand, SUPPRESS keeps argparse from resetting values given before it.
    extra: dict[str, Any] = {"default": argparse.SUPPRESS} if nested else {}
    parser.add_argument("--data-dir", help="personal data folder", **extra)
    parser.add_argument("--vault-dir", help="vault folder (real names behind tokens)", **extra)
    parser.add_argument("--state-dir", help="per-device folder for logs and output (not synced)", **extra)
    parser.add_argument("--config", help=f"config file (default {config.DEFAULT_CONFIG})", **extra)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="veilkeep", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"veilkeep {__version__}")
    add_path_options(parser)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="set up folders and save their paths (safe to re-run)")
    p.add_argument("--topics", help=f"comma-separated topic templates (default: all of {', '.join(scaffold.topic_templates())})")
    p.add_argument("-y", "--yes", action="store_true",
                   help=f"don't ask; use {DEFAULT_DATA_DIR} and {DEFAULT_VAULT_DIR} unless folders are given or configured")
    crypt = p.add_mutually_exclusive_group()
    crypt.add_argument("--encrypt-vault", action="store_true",
                       help="encrypt the vault as tokens.yaml.age, key in the OS keychain (needs veilkeep[encrypt])")
    crypt.add_argument("--decrypt-vault", action="store_true", help="turn vault encryption off again (plaintext tokens.yaml)")
    p.add_argument("--identity-file", metavar="FILE",
                   help="with --encrypt-vault: use the age key in FILE (e.g. from your first device) instead of a new one")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("connect", help="connect an app, or every installed one with --all")
    p.add_argument("app", nargs="?", choices=sorted(connect.APPS))
    p.add_argument("--all", action="store_true", help="connect every app whose config folder exists")
    p.add_argument("--work", action="store_true", help="hide private topics from this app")
    p.add_argument("--dry-run", action="store_true", help="show what would change")
    p.set_defaults(func=cmd_connect)

    p = sub.add_parser("disconnect", help="remove Veilkeep's entry from an app, or from every installed one with --all")
    p.add_argument("app", nargs="?", choices=sorted(connect.APPS))
    p.add_argument("--all", action="store_true", help="disconnect every app whose config folder exists")
    p.add_argument("--dry-run", action="store_true", help="show what would change")
    p.set_defaults(func=cmd_disconnect)

    p = sub.add_parser("doctor", help="check the install: server binary, folders, permissions, app registrations")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("check", help="find real names in files, conflicts and loose ends")
    p.add_argument("--fix", action="store_true", help="replace known real names with their tokens")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("serve", help="run the MCP server on stdio (same as veilkeep-mcp)")
    p.add_argument("--work", action="store_true", help="hide private topics")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("migrate", help="upgrade data files to the current format (backs up first)")
    p.set_defaults(func=cmd_migrate)

    p = sub.add_parser("export", help="copy all topics, tokenised as stored, to a folder or a .zip archive")
    p.add_argument("destination", help="a new folder, or a file name ending in .zip")
    p.add_argument("--with-vault", action="store_true",
                   help="also include the vault: the real values, in plaintext (you will be warned)")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("undo", help="put a topic back to its state before the last change made on this device")
    p.add_argument("topic", nargs="?", help="the topic to undo (default: the most recent change of any topic)")
    p.add_argument("--list", action="store_true", help="show the changes that can be undone instead")
    p.add_argument("--limit", type=int, default=20, help="with --list: how many to show (default 20)")
    p.add_argument("--force", action="store_true", help="restore even if the topic was changed since (by hand or by sync)")
    p.set_defaults(func=cmd_undo)

    p = sub.add_parser("review", help="list, accept or reject facts waiting in 'To review' sections")
    p.add_argument("action", nargs="?", choices=["list", "accept", "reject"], default="list")
    p.add_argument("numbers", nargs="*", type=int, help="numbers from the list")
    p.add_argument("--all", action="store_true", help="every waiting fact")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("log", help="show the access log of this device (every MCP tool call), filtered")
    p.add_argument("--tool", action="append", help="only this tool (repeat, or comma-separate, for several)")
    p.add_argument("--since", help="from this date or time (YYYY-MM-DD or YYYY-MM-DDTHH:MM)")
    p.add_argument("--until", help="up to this date (the whole day) or time")
    p.add_argument("--mode", choices=["personal", "work"], help="only calls from personal or work apps")
    p.add_argument("--limit", type=int, default=50, help="show the most recent N entries (default 50, 0: all)")
    p.add_argument("--json", action="store_true", help="print the raw JSON lines")
    p.set_defaults(func=cmd_log)

    for child in sub.choices.values():
        add_path_options(child, nested=True)
    return parser


def legacy_main(argv: list[str] | None = None) -> None:
    """The old `persona` command, kept for one release."""
    print("note: `persona` is now `veilkeep`; the old command will be removed in a later release.", file=sys.stderr)
    main(argv)


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (config.ConfigError, VeilkeepError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
