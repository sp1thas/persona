"""Clear the clipboard after a delay, but only if it still holds what we put there.

Runs as a detached child (`python -m veilkeep.clipclear`) so it outlives the MCP call.
It receives a SHA-256 of the text, never the text itself.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time


def run(seconds: float, copy: list[str], paste: list[str], digest: str) -> bool:
    time.sleep(seconds)
    try:
        current = subprocess.run(paste, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return False
    text = current.decode("utf-8", errors="replace")
    # Some paste tools (PowerShell) append a trailing newline.
    if digest not in {hashlib.sha256(text.encode()).hexdigest(), hashlib.sha256(text.rstrip("\r\n").encode()).hexdigest()}:
        return False  # the user copied something else meanwhile; leave it alone
    subprocess.run(copy, input=b"", check=False)
    return True


if __name__ == "__main__":
    delay, copy_cmd, paste_cmd, sha = sys.argv[1:5]
    run(float(delay), json.loads(copy_cmd), json.loads(paste_cmd), sha)
