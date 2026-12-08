# Source this from the repo root: copies the FAKE example persona to a fresh temp folder and
# points every VEILKEEP_* variable at it, so the demo never sees a real configuration.
#
#     source demo/setup.sh
#
# Then `vk read family`, `vk --work read family`, ... (see demo/README.md).

VK_DEMO="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/veilkeep-demo.XXXXXX")" && pwd -P)"
cp -R examples/data "$VK_DEMO/data"
cp -R examples/vault "$VK_DEMO/vault"
chmod 700 "$VK_DEMO/vault" && chmod 600 "$VK_DEMO/vault/tokens.yaml"
export VEILKEEP_DATA_DIR="$VK_DEMO/data"
export VEILKEEP_VAULT_DIR="$VK_DEMO/vault"
export VEILKEEP_STATE_DIR="$VK_DEMO/state"
export VEILKEEP_CONFIG="$VK_DEMO/config.toml"   # does not exist: no real config is read
VK_PY="$(pwd)/.venv/bin/python"
[ -x "$VK_PY" ] || VK_PY="$(uv run --quiet python -c 'import sys; print(sys.executable)')"
alias vk="\"$VK_PY\" \"$(pwd)/demo/vk.py\""
cd "$VK_DEMO" || return
