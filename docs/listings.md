# Registry listings (owner checklist)

Ready-to-paste text for listing Veilkeep in MCP registries and directories. Nothing here is
submitted automatically; the owner submits each listing by hand.

> **On hold until the first PyPI release.** Veilkeep is not on PyPI yet (publishing is paused).
> Every listing below installs it with `uvx veilkeep`, and the official registry verifies the
> package on PyPI, so submit nothing until that release exists. A listing whose install
> command fails is worse than none.

## Before you start

- [ ] **Veilkeep is on PyPI.** Finish the one-time PyPI setup, set the `PUBLISH_PYPI`
  repository variable to `true` and cut a release (see `RELEASING.md`). Check that
  `uvx veilkeep --version` works on a clean machine.
- [ ] **That release contains the ownership marker.** The official registry looks for
  `mcp-name: io.github.sp1thas/veilkeep` in the package description on PyPI, which is the
  README. The marker is an HTML comment at the top of `README.md`, so any release cut from
  `main` after it was added carries it.
- [ ] **`server.json` names that release.** `packages[0].version` must be the version on PyPI
  (for example `0.9.0b1`), and the top-level `version` its semver spelling (`0.9.0-beta.1`, which
  the registry sorts correctly). `RELEASING.md` bumps them with `pyproject.toml`, and
  `tests/test_listings.py` fails if they disagree.

## Shared text

Use the same wording everywhere so the listings stay consistent.

| Field | Text |
|---|---|
| Name | Veilkeep |
| Registry name | `io.github.sp1thas/veilkeep` |
| One-line description | One pseudonymized personal context for all your AI apps. Real names stay on your machine. |
| Longer description | Veilkeep gives all your AI apps (Claude Code, Claude Desktop, Cursor, Codex, ...) one personal context, kept as plain markdown in a folder you own. Real names are replaced by placeholders like `{{PARTNER}}` on every save; the real values live in a local vault and are only filled in on your machine. Topics marked private are hidden from apps connected in work mode. Local stdio server, five tools: `read_persona`, `search`, `remember`, `correct`, `write_for_real`. |
| Category | Knowledge & Memory (fallbacks: Memory, Personal knowledge, Privacy, Note taking) |
| Tags | memory, personal-context, privacy, pseudonymization, local-first, markdown |
| Language / scope | Python, local (stdio), macOS / Windows / Linux |
| Repository | https://github.com/sp1thas/veilkeep |
| Website | https://sp1thas.github.io/veilkeep/ |
| Licence | MIT |
| Install | `uvx veilkeep init` (once, chooses the folders), then `uvx veilkeep connect --all` |
| Server command | `uvx veilkeep serve` (work apps: `uvx --from veilkeep veilkeep-work-mcp`) |

Client config snippet, for directories that ask for one:

```json
{
  "mcpServers": {
    "veilkeep": { "command": "uvx", "args": ["veilkeep", "serve"] }
  }
}
```

Work apps (private topics hidden):

```json
{
  "mcpServers": {
    "veilkeep": { "command": "uvx", "args": ["--from", "veilkeep", "veilkeep-work-mcp"] }
  }
}
```

## 1. Official MCP registry (registry.modelcontextprotocol.io)

`server.json` at the repo root is ready (schema `2025-12-11`, PyPI package `veilkeep`, stdio,
run as `uvx veilkeep serve`). PulseMCP and other aggregators read this registry, so publish it
first.

- [ ] Install the publisher: `brew install mcp-publisher` (or the release binary from
  https://github.com/modelcontextprotocol/registry/releases).
- [ ] From the repo root on an up-to-date `main`: `mcp-publisher validate`.
- [ ] `mcp-publisher login github` (sign in as `sp1thas`; the `io.github.sp1thas/` namespace
  requires it).
- [ ] `mcp-publisher publish`.
- [ ] Check: `curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.sp1thas/veilkeep"`.
- [ ] On every later release (which bumps `server.json` too), run `mcp-publisher publish` again.

"Registry validation failed for package" means the PyPI release lacks the `mcp-name` marker
or `server.json` names a version that isn't on PyPI.

## 2. Smithery (smithery.ai)

`smithery.yaml` at the repo root describes a **local** stdio server: the command is
`uvx veilkeep serve` (or `veilkeep-work-mcp` with `work: true`), with optional `dataDir` and
`vaultDir`.

- [ ] Sign in at https://smithery.ai with GitHub and add the `sp1thas/veilkeep` repository.
- [ ] Choose a local (stdio) listing. **Don't enable a hosted deployment**: Veilkeep reads
  files on the user's own machine, and a hosted copy would have no data, or worse, hold it
  on someone else's server. If Smithery only offers hosted builds for this repo, skip
  Smithery rather than adding a Dockerfile.
- [ ] Paste the one-line and longer descriptions; category Memory.

## 3. PulseMCP (pulsemcp.com)

PulseMCP ingests the official registry, so the listing may appear on its own after step 1.

- [ ] Search https://www.pulsemcp.com/servers for "veilkeep" a few days after step 1.
- [ ] If it isn't there, submit at https://www.pulsemcp.com/submit with the repository URL
  and the shared text.

## 4. mcp.so

- [ ] Submit at https://mcp.so/submit: name, repository URL, one-line description,
  category Memory, the client config snippet above.

## 5. Glama (needed for the punkpeye list)

- [ ] Add the server at https://glama.ai/mcp/servers (sign in with GitHub, "Add server",
  repository URL). Glama builds a listing page with a quality score.
- [ ] Once the page exists, optionally add its badge to the README:
  `[![sp1thas/veilkeep MCP server](https://glama.ai/mcp/servers/sp1thas/veilkeep/badges/score.svg)](https://glama.ai/mcp/servers/sp1thas/veilkeep)`.

## 6. awesome-mcp-servers lists

**punkpeye/awesome-mcp-servers** (PR to `README.md`). PRs must link the Glama listing (step 5)
in their description. Add this line to **🧠 Knowledge & Memory**, in alphabetical order:

```markdown
- [sp1thas/veilkeep](https://github.com/sp1thas/veilkeep) [![sp1thas/veilkeep MCP server](https://glama.ai/mcp/servers/sp1thas/veilkeep/badges/score.svg)](https://glama.ai/mcp/servers/sp1thas/veilkeep) 🐍 🏠 🍎 🪟 🐧 - One pseudonymized personal context for all your AI apps: plain markdown in your own folder, real names replaced by placeholders and filled in only on your machine, private topics hidden from work apps.
```

**appcypher/awesome-mcp-servers** (PR to `README.md`). Add to **🗒️ Note Taking**:

```markdown
- [Veilkeep](https://github.com/sp1thas/veilkeep) - One pseudonymized personal context for all your AI apps: plain markdown in your own folder, real names replaced by placeholders and filled in only on your machine, private topics hidden from work apps.
```

**wong2/awesome-mcp-servers** doesn't take PRs. Submit at https://mcpservers.org/submit with
the name, repository URL, one-line description and category Memory.

## After submitting

- [ ] Install from each listing on a clean machine (or a fresh user account) and check the
  command it shows is `uvx veilkeep serve` (or `veilkeep connect`), not `uvx veilkeep` alone,
  which starts the CLI rather than the server.
- [ ] Close issue #33 once the listings are live.
