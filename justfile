# persona: common tasks. Run `just` to list them.

default:
    @just --list

# Install `persona` and `persona-mcp` on your PATH (editable) and enable the commit guard
setup:
    uv tool install --editable . --force
    git config core.hooksPath .githooks
    chmod +x .githooks/pre-commit
    @echo "Installed: $(command -v persona) and $(command -v persona-mcp)"
    @echo "Next: persona init --data-dir <path> --vault-dir <path>"

# Run the test suite
test:
    uv run pytest -q

# Copy the fake example persona to a temp folder and print how to point persona at it
demo:
    #!/usr/bin/env sh
    set -eu
    dir=$(mktemp -d)
    cp -R examples/data "$dir/data"
    cp -R examples/vault "$dir/vault"
    chmod 700 "$dir/vault" && chmod 600 "$dir/vault/tokens.yaml"
    echo "export PERSONA_DATA_DIR=$dir/data PERSONA_VAULT_DIR=$dir/vault PERSONA_STATE_DIR=$dir/state"
    echo "persona check"

# Open the MCP Inspector against the server (needs Node). Pass --work to test work mode.
inspect *args:
    npx @modelcontextprotocol/inspector persona-mcp {{args}}
