# Veilkeep: agent guide for working on this repo

Code for a vendor-agnostic, pseudonymized personal context. This repo contains **code
only**. Real personal data lives in folders configured per device and must never be read,
copied or committed here.

## Layout

- `src/veilkeep/api.py`: the five operations (read, search, remember, correct, write_for_real)
- `src/veilkeep/server.py`: `veilkeep-mcp`, mcp SDK 2.x `MCPServer`; usage rules live in `INSTRUCTIONS` and the tool descriptions
- `src/veilkeep/interview.py`: the `interview` MCP prompt, built from the bundled topic templates
- `src/veilkeep/cli.py`: `veilkeep init | connect | disconnect | check | doctor | serve | migrate | export | undo | review | log`, one module per command (`connect.py` also holds `disconnect`, `history.py` is `undo`, `accesslog.py` is `log` and the log rotation)
- `src/veilkeep/store.py`, `vault.py`, `config.py`: topic files, placeholders, folder resolution; `encryption.py`: optional `tokens.yaml.age` (age + OS keychain, extra `veilkeep[encrypt]`)
- `src/veilkeep/templates/`: `core.md`, topic templates, `.stignore`
- `examples/`: a **fake** persona used by tests and `just demo`
- `docs/`: setup, how it works, security. The single source for the docs site
- `site/`: the docs and landing site (Astro Starlight, own `package.json`, not part of the Python package). `scripts/sync-docs.mjs` copies `docs/*.md` and the README usage sections into it at build time; edit those, not the generated pages. `cd site && npm ci && npm run build`. `.github/workflows/site.yml` builds it on PRs and deploys it to GitHub Pages from `main`

## Roadmap and project management

- Project management is hosted on GitHub: milestones (M0 to M6), issues and the repo's Project board. Nothing lives in another tool.
- `ROADMAP.md` at the repo root is the planning narrative behind them (assessment, milestones, security programme, commercial view). It is deliberately kept local and uncommitted. Never `git add` it.
- When the owner mentions the roadmap, a roadmap change or a product change (scope, priorities, dates, new or dropped features, decisions such as name, licence or commercial direction), reflect it as described in `ROADMAP.md`: update `ROADMAP.md` first, then mirror it on GitHub with `gh` (create, edit, move, relabel or close issues and milestones; keep the Project board in step). Say what changed on both sides.
- Finished work: close the matching issue and tick the item in `ROADMAP.md`. New work discovered while coding: open an issue under the right milestone and add it to `ROADMAP.md`.
- Issues are self-contained: the context, scope, acceptance criteria and milestone go directly in the issue body. Never link or mention `ROADMAP.md` in an issue or PR.
- Every issue is delivered as a pull request: one issue, one branch, one PR whose description says `Closes #<issue>`. No direct pushes to `main`; the issue closes when the PR merges. Keep PRs small and scoped to their issue; split anything larger into more issues first.
- A PR is ready when it has tests, updated docs, a CHANGELOG entry once one exists, and passing CI. Mention in the description which roadmap milestone it belongs to.
- Open a PR for each issue you work on. Merge only after the owner approves it and CI is green; never merge on your own initiative.
- If a roadmap item conflicts with a rule below (the roadmap adds tools or commands beyond those listed in "Keep it small"), ask the owner, then change the rule in the same change.
- Seeding issues from `ROADMAP.md` is done by a script kept outside this repo; it skips existing issues, so re-running is safe.

## Commands

- `just test` runs pytest
- `just setup` installs the CLI in editable mode and enables `.githooks/pre-commit`
- `just inspect [--work]` opens the MCP Inspector

## Rules

- Keep it small: five MCP tools (`read_persona`, `remember`, `correct`, `write_for_real`, `search`; `interview` is an MCP prompt, not a tool); CLI commands `init`, `connect`, `disconnect`, `check`, `doctor`, `serve`, `migrate`, `export`, `undo`, `review`, `log`. Prefer improving these over adding new ones. Forgetting a fact is `correct` with an empty `new`, not a separate tool; export, undo, the change log and the review queue are CLI commands, not MCP tools.
- Every write to topic files goes through `api.remember` / `api.correct` (or `check --fix`,
  `migrate`, `review` and `undo`), so tokenizing always happens, and runs inside
  `store.recording` so it lands in the change log that `undo` reads. Read-modify-write cycles run inside
  `store.write_lock` so concurrent apps cannot lose updates (`migrate` holds it for the whole run;
  the lock is not reentrant, so code already holding it calls e.g. `check.check(..., locked=True)`).
  `undo` never reverts `migrate` changes. The vault is written only by `Vault.save`.
- MCP tools never return vault values; `write_for_real` returns a location.
- Log every MCP tool call to `access.jsonl` through `accesslog.append` (it rotates the file).
- Re-read config per call; don't cache paths or files in the server.
- Tests use copies of `examples/` in `tmp_path` (data folders inside this repo are rejected
  by design). `conftest.py` isolates the environment from the real config.
- Keep example data obviously fake. Never put real names or details in templates, docs or tests.
- When behaviour or formats change, update `docs/` in the same change.
