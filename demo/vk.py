"""A tiny MCP client for the demo: starts `veilkeep-mcp` over stdio, calls one tool, prints the reply.

What it prints is exactly what an AI app (and so the AI vendor) receives from Veilkeep.

    vk [--work] read [TOPIC]
    vk [--work] search WORDS
    vk [--work] remember TOPIC FACT [TOKEN=Real Name ...]
    vk [--work] write TEXT NAME          (write_for_real to a file in the outbox)

Safety: it refuses to run unless all four VEILKEEP_* variables point at a temporary demo
folder (see demo/setup.sh), so it can never touch a real configuration.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ENV = ("VEILKEEP_DATA_DIR", "VEILKEEP_VAULT_DIR", "VEILKEEP_STATE_DIR", "VEILKEEP_CONFIG")


def demo_env() -> dict[str, str]:
    """The VEILKEEP_* variables, checked to all live under the temp folder."""
    temp = Path(tempfile.gettempdir()).resolve()
    env = {}
    for name in ENV:
        value = os.environ.get(name, "")
        if not value or temp not in Path(value).resolve().parents:
            sys.exit(f"vk: {name} must point inside {temp} (run: source demo/setup.sh)")
        env[name] = value
    return env


def call(tool: str, arguments: dict, *, work: bool) -> str:
    params = StdioServerParameters(
        command=sys.executable,
        # The same entry points `veilkeep connect` registers: veilkeep-mcp, or veilkeep-work-mcp for work apps.
        args=["-m", "veilkeep.work" if work else "veilkeep.server"],
        env={"PATH": os.environ.get("PATH", ""), **demo_env()},
    )

    async def go() -> str:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool, arguments)
                return "\n".join(block.text for block in result.content if hasattr(block, "text"))

    return asyncio.run(asyncio.wait_for(go(), timeout=60))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="vk", description=__doc__.splitlines()[0])
    parser.add_argument("--work", action="store_true", help="act as a work app (veilkeep-work-mcp: private topics hidden)")
    sub = parser.add_subparsers(dest="command", required=True)
    read = sub.add_parser("read")
    read.add_argument("topic", nargs="?", default="")
    search = sub.add_parser("search")
    search.add_argument("words", nargs="+")
    remember = sub.add_parser("remember")
    remember.add_argument("topic")
    remember.add_argument("fact")
    remember.add_argument("names", nargs="*", metavar="TOKEN=Real Name")
    write = sub.add_parser("write")
    write.add_argument("text")
    write.add_argument("name")
    args = parser.parse_args(argv)

    if args.command == "read":
        tool, arguments = "read_persona", {"topic": args.topic}
    elif args.command == "search":
        tool, arguments = "search", {"query": " ".join(args.words)}
    elif args.command == "remember":
        names = dict(pair.split("=", 1) for pair in args.names)
        tool, arguments = "remember", {"topic": args.topic, "fact": args.fact, "new_names": names}
    else:
        tool, arguments = "write_for_real", {"text": args.text, "to": "file", "name": args.name}
    print(call(tool, arguments, work=args.work))


if __name__ == "__main__":
    main()
