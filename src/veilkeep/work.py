"""veilkeep-work-mcp: the MCP server for work apps.

Work mode by construction: there is no flag to turn it off, and it never keeps private
topics or vault entries (only vault entries marked `work: true`) in memory. Register it
with `veilkeep connect <app> --work`.
"""

from __future__ import annotations

import sys

from veilkeep import server


def main() -> None:
    extra = [arg for arg in sys.argv[1:] if arg not in {"--work"}]
    # Paths come from the config file or the VEILKEEP_* variables; the work server takes no options.
    if extra:
        print("veilkeep-work-mcp: takes no options; configure paths with `veilkeep config` or VEILKEEP_* variables.", file=sys.stderr)
        raise SystemExit(2)
    server.main_with(None, work=True)


if __name__ == "__main__":
    main()
