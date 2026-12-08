# Contributing

Thanks for helping. Please read this page and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) first. Report security problems privately as described in [SECURITY.md](SECURITY.md).

## Set up

Requirements: Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just).

```bash
git clone https://github.com/sp1thas/veilkeep
cd veilkeep
just setup      # editable install and the pre-commit guard
just test       # pytest (includes the tokenisation benchmark; add cases to tests/data/tokenisation_corpus.yaml)
```

`just demo` and `just inspect` run against the fake persona in `examples/`.

## Workflow

- **One issue, one pull request.** Start from an issue (open one if none exists) and say `Closes #<issue>` in the pull request description. Keep it small and scoped to that issue; split anything larger into more issues first.
- Branch from `main`; do not push to `main` directly.
- Add or update tests for behaviour changes, and update `docs/` in the same change.
- Add an entry under **Unreleased** in [CHANGELOG.md](CHANGELOG.md).
- `just test` must pass before you open the pull request. CI also enforces a coverage floor (`uv run pytest --cov` shows the report).

## Rules that are not negotiable

The rules in [AGENTS.md](AGENTS.md) apply to human contributors too. The most important:

- **This repo contains code only.** Never commit real personal data, real names, or your own persona or vault files. Test and example data must be obviously fake.
- Every write to topic files goes through `api.remember` / `api.correct`, so tokenising always happens. The vault is written only by `Vault.save`.
- MCP tools never return vault values.
- Keep it small: prefer improving the existing tools over adding new ones.

Pull requests that break these will be asked to change.

## Good first contributions

Tests for untested modules (`cli`, `connect`, `scaffold`, `guard`), tokenisation edge cases, documentation fixes, and support for more AI apps in `veilkeep connect`.
