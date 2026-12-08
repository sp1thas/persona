# Pennyloom integration (spec)

**Status:** proposed spec, not implemented. The implementation lives on the Pennyloom side and
is tracked in [sp1thas/pennyloom#99](https://github.com/sp1thas/pennyloom/issues/99). Nothing
in Veilkeep changes for it.

[Pennyloom](https://github.com/sp1thas/pennyloom) is a local-first household finance app
(Next.js and SQLite): bank statements in, one categorised CSV out, with AI tasks (categoriser,
rule compiler, rule prompt improvement) on a model the owner picks through OpenRouter. It
already keeps owner-authored household context. This page specifies how Pennyloom can
optionally read household facts from Veilkeep over MCP, so the owner does not have to keep the
same facts in two places.

## Goal and non-goals

**Goal.** Pennyloom's AI tasks get the household facts the transactions cannot tell (who is in
the household, rent, loans, childcare, routines) from Veilkeep, with real names replaced by
placeholders, read-only.

**Optional and off by default on both sides.** Veilkeep needs no setting, no new tool and no
new command: Pennyloom is one more MCP app that launches `veilkeep serve`. Pennyloom does
nothing until the owner turns the integration on in its Settings. Either app works fully
without the other.

**Non-goals (v1):**

- Writing to Veilkeep. Pennyloom never calls `remember`, `correct` or `write_for_real`.
- Sending Pennyloom data to Veilkeep. Transactions, accounts and rules stay in Pennyloom's
  SQLite database.
- Replacing Pennyloom's own household context. That stays owner-authored in Pennyloom;
  Veilkeep facts are shown next to it, never merged into it.
- Re-exposing Veilkeep facts through Pennyloom's own MCP endpoint (`/api/mcp`). An MCP client
  that wants Veilkeep facts connects to Veilkeep directly, so its calls are logged and limited
  by Veilkeep (see [open questions](#open-questions-for-the-owner)).
- A network transport. Veilkeep stays stdio only.

## Transport and configuration

Pennyloom is the MCP **client**; Veilkeep is the server, launched as a child process over
stdio, exactly like Claude Desktop or Cursor launch it:

```
Pennyloom (Next.js server process)
  └─ spawn: veilkeep serve        ← MCP over stdio, JSON-RPC on stdin/stdout
```

- Pennyloom spawns the command with the MCP TypeScript SDK's stdio client transport, without a
  shell, and keeps one connection open while the integration is on (Veilkeep re-reads its
  config and files on every call, so a long-lived process sees changes without a restart). It
  closes the process when the setting is turned off or the app stops.
- It sends the client info name `pennyloom` (and its version) in the MCP `initialize` request.
- Veilkeep runs on the same machine as the Pennyloom **server**, with its usual config and
  data folder. On a home-server install that is the server, not the browser's device.

Settings on the Pennyloom side (proposed, stored with its other settings):

| Setting | Default | Notes |
|---|---|---|
| Use Veilkeep | off | Nothing is spawned while off |
| Command | `veilkeep` | An absolute path is recommended (for example the one `veilkeep doctor` reports); `uvx` works too |
| Arguments | `serve` | `veilkeep-mcp` with no arguments is equivalent |
| Topics | `family`, `finance`, `home` | The allow-list; see [below](#private-vs-work-mode) |

Only the signed-in owner can change these; the command runs as the Pennyloom server's user.

## What is exposed

Veilkeep's MCP surface is unchanged: five tools and one prompt (see
[How it works](../how-it-works.md)). Pennyloom uses a strict subset:

| Tool | Pennyloom may call it? | How |
|---|---|---|
| `read_persona` | Yes | Only with `topic` set to an allow-listed topic. Not without a topic: the overview includes `core.md` (background, work), which a finance app does not need |
| `search` | Yes | Only with `topic` set to an allow-listed topic, for a large topic that `read_persona` cut off, or for a question the owner asked. Parameters `query`, `topic`, `limit`, `offset` |
| `remember` | No | v1 is read-only |
| `correct` | No | v1 is read-only |
| `write_for_real` | No | Pennyloom writes nothing addressed to real people |

The `interview` prompt is not used either.

**Why read-only.** Pennyloom's own rule is that household context is entered by the owner and
never inferred from transactions or written by a model. A Pennyloom task that called `remember`
would be a model writing facts it inferred from bank text into the owner's personal context,
which breaks that rule on both sides. If the owner wants a fact in Veilkeep, they tell an app
directly, as they do today.

**Placeholders stay placeholders.** Facts arrive as written in Veilkeep, for example
`{{PARTNER}} works at a hospital` or `{{CHILD_1}}, age 8; after-school club three days a week`.
Pennyloom passes them into its prompts verbatim, never tries to resolve, guess or ask for the
values behind `{{...}}`, and stores model output that contains placeholders as written.
Pennyloom never receives vault values: the tools never return them, by design.

**Not persisted.** Pennyloom keeps Veilkeep facts in memory only (a short cache, for example
5 minutes), not in `db.sqlite`, its config backups or exports. Copying them into another store
would put them outside Veilkeep's folder, change log and access log.

**Visible to the owner.** Pennyloom's Context page shows, read-only and labelled "From
Veilkeep", which topics were read and their text, so the owner sees exactly what goes into
prompts.

## Private vs work mode

Veilkeep has two servers. The personal one (`veilkeep serve`, `veilkeep-mcp`) serves every
topic; the work one (`veilkeep-work-mcp`, or `veilkeep serve --work`) never serves topics marked
`private` and fills only vault entries marked `work: true` (see
[what work mode guarantees](../security.md#what-work-mode-guarantees-and-what-it-doesnt)).

Pennyloom is a **personal** app and uses the **personal** server. Work mode exists so an
employer's tools never see private topics; household money is exactly what it hides. The topics
that make the integration useful (`family`, `finance`, typically `home`) are the ones most
owners mark private, so through the work server Pennyloom would get little or nothing. Pointing
the command at `veilkeep-work-mcp` would work technically, but it is not a supported setup.

Since the personal server can read every topic, the limit lives on the Pennyloom side: the
**topic allow-list**. Pennyloom calls `read_persona` and `search` only with an allow-listed
`topic`, enforced in its code before any call, so `health`, `career` or `media` are never read
unless the owner adds them. A topic that does not exist simply returns Veilkeep's "There is no
topic ..." reply, which Pennyloom treats as empty.

## Data flow

```
  bank statements                              owner's Veilkeep folder
        │                                      topics/*.md (placeholders)
        ▼                                      vault/tokens.yaml (real values)
┌──────────────────────────┐                          │
│ Pennyloom server         │  MCP stdio (local)  ┌────┴──────────────────┐
│  db.sqlite: transactions,│ ──read_persona────▶ │ veilkeep serve        │
│  accounts, rules, own    │ ◀─facts with {{X}}─ │  (personal server)    │
│  household context       │                     │  logs every call to   │
│  Veilkeep facts: memory  │                     │  state/access.jsonl   │
└──────────┬───────────────┘                     └───────────────────────┘
           │ HTTPS (OpenRouter), only for AI tasks       vault values never
           ▼                                             leave this box
┌──────────────────────────────────────────────────────────────────────┐
│ LLM vendor receives: Pennyloom's prompt as today (bank descriptions, │
│ amounts, account and person fields, categories) + allow-listed       │
│ Veilkeep facts with {{PLACEHOLDERS}}. Never vault values.            │
└──────────────────────────────────────────────────────────────────────┘
```

- Transactions stay in Pennyloom's SQLite database and are never sent to Veilkeep.
- Household facts come from Veilkeep with placeholders, over a local pipe.
- What reaches the LLM vendor is what Pennyloom already sends for a task, plus the
  allow-listed facts. Veilkeep does not pseudonymize Pennyloom's own data: a bank description
  with a real name in it reaches the vendor exactly as it does today.

**Honest limits, both apps.** Placeholders hide names, not context
([Honest limits](../limits.md)). Rent, ages, employer sector and routines are plain text in
the facts, and the vendor sees them. Mixing the two sources adds one more way to narrow things
down: if a Pennyloom prompt names a person from its accounts table and a Veilkeep fact
describes `{{PARTNER}}`, the model may connect the two. The allow-list and the "From Veilkeep"
view on the Context page are how the owner keeps this in check.

## Logging

Every call Pennyloom makes is a normal MCP tool call, so it lands in Veilkeep's
`access.jsonl` like any other app's, with `mode: personal`, the tool and the topic (search
queries are not logged, only term counts), and shows in `veilkeep log`.

Pennyloom identifies itself with the client info name `pennyloom`. Today `access.jsonl` does
not record the client name, so Pennyloom's calls cannot be told apart from other personal apps
in the log; recording it is an [open question](#open-questions-for-the-owner) for a separate
Veilkeep change. Pennyloom may keep its own record of calls (time, tool, topic, ok or error),
never the fact text.

## Failure modes

The integration must never break Pennyloom. Every failure means "run the task without Veilkeep
facts" plus a visible status in Settings.

| Failure | What Pennyloom sees | How it degrades |
|---|---|---|
| Integration off (default) | Nothing | No process, prompts unchanged |
| Veilkeep not installed, or command not found | Spawn error (`ENOENT`) | Status "Veilkeep command not found"; retry at most once a minute |
| Veilkeep misconfigured (no `veilkeep init` yet, bad folder) | Process exits at start with a readable message on stderr | Show the first stderr line; tasks run without facts |
| No `read_persona` in `tools/list` (incompatible version) | Handshake check fails | Status "incompatible Veilkeep version"; disconnect |
| Timeout (suggested 5 s to connect, 5 s per call) | No reply | Abandon the call, restart the process on the next use |
| Process crashes mid-session | Transport closed | Reconnect lazily on the next use |
| Tool replies with an error text (for example `Can't read: ...` for a file in a newer data format) | A normal text result | Treat the topic as empty; show the text in Settings |
| Topic not on disk | "There is no topic ..." reply | Treat as empty |

Pennyloom treats tool replies as opaque text for the prompt and does not parse them.

## Versioning

Pennyloom depends only on:

- the tool names `read_persona` and `search`,
- their parameters: `read_persona(topic)` and `search(query, topic, limit, offset)`,
- replies being plain text in which placeholders look like `{{NAME}}`,
- the commands `veilkeep serve` and `veilkeep-mcp` starting the personal server on stdio.

It does not read Veilkeep's files, so the [data format versions](../format.md) do not affect it.
There is no written compatibility promise for the MCP surface on `main` yet; this spec assumes
the tool names and parameters above stay stable within a major version and that any rename or
removal is announced in the changelog as a breaking change. When such a promise is published,
it replaces this assumption. Pennyloom checks `tools/list` on connect and turns the
integration off with a clear status if `read_persona` is missing, rather than failing at call
time. A test in this repo (`tests/test_integration_specs.py`) fails if a tool this spec names is
renamed or removed.

## Open questions for the owner

1. **Client name in the access log.** Should Veilkeep record the MCP client info name as a
   `client` field in `access.jsonl` (and a `--client` filter in `veilkeep log`)? It would make
   Pennyloom's reads, and every other app's, attributable. It is a small Veilkeep change that
   needs its own issue.
2. **Default allow-list.** Is `family`, `finance`, `home` right, or should it start empty so
   the owner picks every topic?
3. **Search.** Allow `search` in v1, or start with `read_persona(topic)` only?
4. **Re-exposing through Pennyloom's MCP.** Should Pennyloom's `get_context` ever include
   Veilkeep facts for external advisers? This spec says no for v1, because the adviser can
   connect to Veilkeep directly and be logged and limited there.
5. **Writes later.** Is there a case for a later version proposing facts back (for example
   "rent changed to ..."), which the owner accepts through `veilkeep review`? Out of scope for v1.

## Implementation

Implementation is a separate issue on the Pennyloom side:
[sp1thas/pennyloom#99](https://github.com/sp1thas/pennyloom/issues/99), "Optional: read
household facts from veilkeep over MCP". This page is the spec it follows; Veilkeep itself
needs no change for v1.
