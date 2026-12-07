# persona: agent guide for working on this repo

Code for a vendor-agnostic, pseudonymized personal context. This repo contains **code
only**. Real personal data lives in folders configured per device and must never be read,
copied or committed here.

## Layout

- `src/persona/api.py`: the four operations (read, remember, correct, write_for_real)
- `src/persona/server.py`: `persona-mcp`, mcp SDK 2.x `MCPServer`; usage rules live in `INSTRUCTIONS` and the tool descriptions
- `src/persona/cli.py`: `persona init | connect | check | serve | migrate`, one module per command
- `src/persona/store.py`, `vault.py`, `config.py`: topic files, placeholders, folder resolution
- `src/persona/templates/`: `core.md`, topic templates, `.stignore`
- `examples/`: a **fake** persona used by tests and `just demo`
- `docs/`: setup, how it works, security

## Commands

- `just test` runs pytest
- `just setup` installs the CLI in editable mode and enables `.githooks/pre-commit`
- `just inspect [--work]` opens the MCP Inspector

## Rules

- Keep it small: four MCP tools, five CLI commands. Prefer improving these over adding new ones.
- Every write to topic files goes through `api.remember` / `api.correct` (or `check --fix`
  and `migrate`), so tokenizing always happens. The vault is written only by `Vault.save`.
- MCP tools never return vault values; `write_for_real` returns a location.
- Log every MCP tool call to `access.jsonl`.
- Re-read config per call; don't cache paths or files in the server.
- Tests use copies of `examples/` in `tmp_path` (data folders inside this repo are rejected
  by design). `conftest.py` isolates the environment from the real config.
- Keep example data obviously fake. Never put real names or details in templates, docs or tests.
- When behaviour or formats change, update `docs/` in the same change.
