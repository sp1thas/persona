"""veilkeep-mcp: the MCP server every app launches over stdio.

    veilkeep-mcp          personal apps: all topics
    veilkeep-mcp --work   work apps: private topics hidden

Paths are re-read on every call, so changes synced by Syncthing apply without a restart.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from veilkeep import api, config, interview, store
from veilkeep.store import VeilkeepError

INSTRUCTIONS = """\
Veilkeep holds what the user wants AI apps to know about them: background, family, work,
money, preferences. Use it whenever knowing the user would make your answer better.

- Start with read_persona() for the overview; read a topic only when the task needs it.
  To find specific facts, especially in large topics, use search(query) instead.
- Text uses placeholders like {{PARTNER}} for real people, places and identifiers. Keep
  them exactly as they are. Never guess, ask for or repeat the real values.
- When the user tells you something lasting about themselves, save it with remember()
  and tell them in one line what you saved. Use correct() when something changed, and
  correct() with an empty new to forget a fact the user wants gone.
- For anything addressed to real people (a message, an email, a form), write it with the
  placeholders and call write_for_real(). You won't see the filled-in text.
- Don't use your own built-in memory for personal facts; use Veilkeep.
"""

PLACEHOLDER_RULES = (
    "Known real names are replaced with their {{TOKENS}} automatically. For a person, place or "
    "identifier that has no token yet, write a role-based token in the text (e.g. {{SISTER}}, "
    "{{CITY_SISTER}}) and pass new_names={'SISTER': '<real value>'}. Names, emails, phone numbers "
    "and IBANs left in the text are not saved: the reply lists them; tokenise the personal ones, "
    "and pass keep=['<value>'] for anything that is not personal."
)


def build(*, work: bool = False, overrides: dict | None = None) -> MCPServer:
    overrides = overrides or {}
    mcp = MCPServer("veilkeep", instructions=INSTRUCTIONS)
    mode = "work" if work else "personal"

    def paths() -> config.Paths:
        return config.resolve(**overrides)

    def log(p: config.Paths, tool: str, **fields) -> None:
        store.ensure_private_dir(p.state_dir)
        record = {"ts": datetime.now().isoformat(timespec="seconds"), "mode": mode, "tool": tool, **fields}
        fd = os.open(p.state_dir / "access.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")

    @mcp.tool()
    def read_persona(topic: str = "") -> str:
        """Without a topic: the user's overview and the list of topics with a one-line summary
        each. With a topic (e.g. "finance"): that topic's facts. Read only the topics the task
        needs. Very large topics are cut off with a note; use search() to find the rest."""
        p = paths()
        try:
            text = api.read(p, topic, work=work)
        except VeilkeepError as exc:  # e.g. a file in a newer data format: say so instead of a stack trace
            log(p, "read_persona", topic=topic or None, error=str(exc))
            return f"Can't read: {exc}"
        log(p, "read_persona", topic=topic or None)
        return text

    @mcp.tool()
    def search(query: str, topic: str = "", limit: int = api.DEFAULT_SEARCH_LIMIT, offset: int = 0) -> str:
        """Find saved facts by words (e.g. query="school holidays"), ranked best first, with the
        topic and section of each. Matching ignores case and accents; it is word matching, not
        semantic search, so try other words if nothing comes back. Optional topic limits the
        search to one topic. Results come in pages of `limit` (at most 50); when there are more,
        the reply says which offset to pass next. Real names in the query are matched through
        their {{PLACEHOLDERS}}."""
        p = paths()
        try:
            result = api.search(p, query, topic, limit, offset, work=work)
        except VeilkeepError as exc:
            # The query itself is not logged: it may hold personal details.
            log(p, "search", topic=topic or None, error=str(exc))
            return f"Can't search: {exc}"
        found_in = sorted({r["topic"] for r in result["results"]})
        log(p, "search", topic=topic or None, terms=result["terms"], total=result["total"],
            offset=offset, returned=len(result["results"]), topics=found_in)
        if not result["results"]:
            return ("No more matches." if result["total"] else
                    "No saved fact matches those words. Try other words, or read_persona() for the topic list.")
        first = result["offset"] + 1
        last = result["offset"] + len(result["results"])
        lines = [f"{result['total']} match(es); showing {first}-{last}:"]
        for r in result["results"]:
            where = f"{r['topic']} › {r['section']}" if r["section"] else r["topic"]
            lines.append(f"- [{where}] {r['fact']}")
        if result["next_offset"] is not None:
            lines.append(f"More: call search again with offset={result['next_offset']}.")
        return "\n".join(lines)

    @mcp.tool(description=(
        'Save one lasting fact about the user, e.g. topic="family", fact="{{SISTER}} lives in '
        '{{CITY_SISTER}}". Use an existing topic when one fits (see read_persona); a new topic name '
        'creates it. section is optional (an existing "## Section" of that topic). ' + PLACEHOLDER_RULES
    ))
    def remember(topic: str, fact: str, section: str = "", new_names: dict[str, str] | None = None,
                 keep: list[str] | None = None) -> str:
        p = paths()
        try:
            result = api.remember(p, topic, fact, section, new_names, keep, work=work)
        except api.Unconfirmed as exc:
            log(p, "remember", topic=topic, unconfirmed=[c.kind for c in exc.candidates])
            return f"Not saved: {exc}"
        except VeilkeepError as exc:
            log(p, "remember", topic=topic, error=str(exc))
            return f"Not saved: {exc}"
        log(p, "remember", topic=result["topic"], new_names=result["new_names"], pending_review=result["pending_review"])
        where = f"{result['topic']} › {result['section']}" + (" (new topic)" if result["new_topic"] else "")
        if result["pending_review"]:
            return (f"Queued for the user's review (goes to {where} once they accept it with `veilkeep review`): "
                    f"{result['saved']}")
        return f"Saved to {where}: {result['saved']}"

    @mcp.tool(description=(
        'Replace a saved fact, or delete (forget) it by leaving new empty. old must be the saved line '
        'exactly as read_persona shows it (without the leading "- "). ' + PLACEHOLDER_RULES
    ))
    def correct(topic: str, old: str, new: str = "", new_names: dict[str, str] | None = None,
                keep: list[str] | None = None) -> str:
        p = paths()
        try:
            result = api.correct(p, topic, old, new, new_names, keep, work=work)
        except api.Unconfirmed as exc:
            log(p, "correct", topic=topic, unconfirmed=[c.kind for c in exc.candidates])
            return f"Not changed: {exc}"
        except VeilkeepError as exc:
            log(p, "correct", topic=topic, error=str(exc))
            return f"Not changed: {exc}"
        log(p, "correct", topic=result["topic"], removed=result["new"] is None)
        return f"Removed from {result['topic']}." if result["new"] is None else f"Updated in {result['topic']}: {result['new']}"

    @mcp.tool()
    def write_for_real(text: str, to: str = "clipboard", name: str = "") -> str:
        """Fill the {{TOKENS}} in text with real values on the user's machine and put the result
        in their clipboard (to="clipboard") or a file (to="file", optional name). You won't see
        the result; tell the user where it is."""
        p = paths()
        try:
            result = api.write_for_real(p, text, to, name, work=work)
        except VeilkeepError as exc:
            log(p, "write_for_real", to=to, chars=len(text), error=str(exc))
            return f"Not written: {exc}"
        destination = "clipboard" if to == "clipboard" else result["written_to"]
        log(p, "write_for_real", to=to, destination=destination, chars=result["chars"], filled=result["filled"])
        message = f"Done: the text with real names is in {result['written_to']}."
        if result["unknown"]:
            message += f" These placeholders have no saved value and were left as-is: {', '.join(result['unknown'])}."
        return message

    @mcp.prompt(name="interview", title="Interview me", description=(
        "A guided interview that fills the topics: the app asks questions topic by topic and saves "
        "each answer with remember" + (" (public topics only in work apps)." if work else
                                       ", with placeholders and new_names for real names.")
    ))
    def interview_prompt(
        topic: Annotated[str, Field(description="Interview about this topic only (e.g. family). Empty: all topics.")] = "",
    ) -> str:
        # Built from the bundled templates only: reads no personal data, so nothing to log.
        return interview.text(topic, work=work)

    return mcp


def main_with(overrides: dict | None = None, *, work: bool = False) -> None:
    try:
        config.resolve(**(overrides or {}))  # fail fast with a readable error
    except config.ConfigError as exc:
        print(f"veilkeep-mcp: {exc}", file=sys.stderr)  # apps show this in their MCP log
        raise SystemExit(1) from None
    build(work=work, overrides=overrides).run()


def legacy_main() -> None:
    """The old `persona-mcp` command, kept for one release so existing app configs keep working."""
    print("veilkeep-mcp: `persona-mcp` is now `veilkeep-mcp`; run `veilkeep connect <app>` again.", file=sys.stderr)
    main()


def main() -> None:
    parser = argparse.ArgumentParser(prog="veilkeep-mcp", description=__doc__)
    parser.add_argument("--work", action="store_true", help="hide private topics")
    parser.add_argument("--client", help=argparse.SUPPRESS)  # removed; see below
    for option in ("--data-dir", "--vault-dir", "--state-dir", "--config"):
        parser.add_argument(option)
    args = parser.parse_args()
    if args.client:
        print("veilkeep-mcp: --client is no longer supported. Run `veilkeep connect <app>` again.", file=sys.stderr)
        raise SystemExit(1)
    overrides = {"data_dir": args.data_dir, "vault_dir": args.vault_dir, "state_dir": args.state_dir, "config_file": args.config}
    main_with(overrides, work=args.work)


if __name__ == "__main__":
    main()
