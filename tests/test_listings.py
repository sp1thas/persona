"""server.json and smithery.yaml stay consistent with the package they list."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml
from packaging.version import Version

import veilkeep

ROOT = Path(__file__).resolve().parents[1]
NAME = "io.github.sp1thas/veilkeep"


def server_json() -> dict:
    return json.loads((ROOT / "server.json").read_text(encoding="utf-8"))


def test_server_json_matches_the_package():
    server = server_json()
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    (package,) = server["packages"]
    assert server["name"] == NAME
    # The PyPI release (PEP 440, 0.9.0b1) and the registry's semver spelling of it (0.9.0-beta.1).
    assert package["version"] == project["version"] == veilkeep.__version__
    assert Version(server["version"]) == Version(project["version"]) and "-" in server["version"]
    assert package["registryType"] == "pypi" and package["identifier"] == project["name"]
    assert package["transport"] == {"type": "stdio"}
    assert 0 < len(server["description"]) <= 100  # the registry's limit
    # `uvx veilkeep` alone would start the CLI; the server needs `serve`.
    assert package["runtimeHint"] == "uvx"
    assert package["packageArguments"] == [{"type": "positional", "value": "serve"}]


def test_readme_carries_the_registry_ownership_marker():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    # The marker must be followed by a boundary (whitespace or the comment close).
    assert re.search(rf"mcp-name: {re.escape(NAME)}(\s|-->)", readme)


def test_smithery_runs_the_local_stdio_server():
    config = yaml.safe_load((ROOT / "smithery.yaml").read_text(encoding="utf-8"))
    start = config["startCommand"]
    assert start["type"] == "stdio" and "runtime" not in config  # local only, never hosted
    assert '["veilkeep", "serve"]' in start["commandFunction"]
    assert "veilkeep-work-mcp" in start["commandFunction"]
