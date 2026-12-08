# Comparison

There are many memory tools for AI apps. This page compares Veilkeep with six of them, so
you can tell whether it fits what you need. **As of 2026-12**, based only on each project's
public README or docs (linked under [Sources](#sources)). Projects change quickly; check
their pages before you decide. If something here is wrong or out of date, please
[open an issue](https://github.com/sp1thas/veilkeep/issues).

"Not described" means the source does not mention the feature. It does not mean the project
cannot do it.

## At a glance

| | Where memory is stored | Who writes it | MCP | Real names in stored memory | Licence |
|---|---|---|---|---|---|
| **Veilkeep** | Markdown topic files in a local folder you choose; real names in a separate vault file (optionally encrypted) | The app, through `remember` / `correct`; or you, in any editor | Yes: local stdio server, five tools | Replaced by placeholders on every save; filled in only on your machine | MIT |
| **Official MCP memory server** | A local JSONL file (knowledge graph of entities, relations and observations) | The app, through graph tools such as `create_entities` and `add_observations` | Yes: local server (npx or Docker) | Stored as written (the README's example entity is a person's name) | MIT and Apache-2.0 (the MCP project is moving to Apache-2.0) |
| **Basic Memory** | Markdown files on your disk with a local SQLite index; optional paid cloud with sync | The app and you, in the same files | Yes | Not described | AGPL-3.0 |
| **Mem0** | Library, self-hosted server or Mem0 Platform (managed); vector store plus extracted entities | An LLM extracts memories from conversations (OpenAI `gpt-5-mini` by default; others supported) | Hosted MCP server and coding-agent plugins, both with a Mem0 Platform account or API key | Not described | Apache-2.0 |
| **OpenMemory** (by Mem0) | Sessions of the coding tools themselves | Not a memory store: it copies coding sessions between Claude Code, Codex and OpenCode | Not described | Not described | MIT |
| **Supermemory** | Hosted API, or "Supermemory local" on your machine (`~/.supermemory`) | Extracts facts and user profiles from conversations and documents with an LLM | Yes: hosted MCP server and plugins | Not described | MIT (repository) |
| **Zep** / **Graphiti** | Zep Cloud (managed); Graphiti, its open-source engine, on your own graph database (Neo4j, FalkorDB, Neptune or embedded) | An LLM builds a temporal context graph from conversations and business data (Graphiti defaults to OpenAI for inference and embeddings) | Yes: Zep through MCP; Graphiti ships a reference MCP server | Not described | Zep Cloud: commercial service; Graphiti: Apache-2.0 |
| **claude-mem** | Local SQLite (`~/.claude-mem/claude-mem.db`) with Chroma for semantic search; optional cloud sync | Hooks capture what the coding agent does and an observer model summarises it | Yes: MCP search tools | Text wrapped in `<private>` tags is not stored; otherwise not described | Apache-2.0 |

## How they differ from Veilkeep

- **What the memory is about.** Veilkeep holds facts about **you** (background, family, work,
  money, preferences) that you want every app to know. claude-mem and OpenMemory are about
  **coding sessions**; Zep and Mem0 are built mainly for developers adding memory to their own
  agents and products; Basic Memory is a general knowledge base of notes.
- **Who decides what is saved.** In Veilkeep (and the official server and Basic Memory) the app
  you are talking to saves a fact when you tell it something; nothing else reads your
  conversations. Mem0, Supermemory, Zep and claude-mem run an extraction or observer model
  over conversations or activity, which saves more without asking but sends that text to the
  model doing the extraction.
- **Names.** Veilkeep is the only one of these whose documentation describes replacing real
  names in stored memory with placeholders, keeping the real values in a separate vault, and
  hiding private topics from apps connected in work mode. claude-mem's `<private>` tags are the
  closest feature: they keep tagged text out entirely, rather than storing it pseudonymised.
- **Where it runs.** Veilkeep, the official server, Basic Memory (local), Supermemory local,
  Graphiti and claude-mem can keep data on your machine. Mem0's MCP server and plugins, and Zep
  Cloud, use hosted services.

## When something else fits better

- You want **semantic or graph search** over a large body of notes or documents: Basic Memory,
  Supermemory, Graphiti or Mem0. Veilkeep's `search` is plain word matching.
- You want memory **captured automatically** from every coding session: claude-mem.
- You are **building a product** that needs per-user memory at scale behind an API: Mem0,
  Supermemory or Zep.
- You want a **shared team workspace**: Basic Memory Teams, claude-mem's TeamBrain. Veilkeep is
  for one person.
- You want the **smallest possible** local memory with no Python: the official MCP memory
  server.

And what Veilkeep does not do even for its own use case is on the
[Honest limits](limits.md) page.

## Sources

Read on 2026-12-08.

- Official MCP memory server: [README](https://github.com/modelcontextprotocol/servers/blob/main/src/memory/README.md)
- Basic Memory: [README](https://github.com/basicmachines-co/basic-memory/blob/main/README.md)
- Mem0: [README](https://github.com/mem0ai/mem0/blob/main/README.md), [Mem0 MCP docs](https://github.com/mem0ai/mem0/blob/main/docs/platform/mem0-mcp.mdx) (the earlier standalone [mem0-mcp](https://github.com/mem0ai/mem0-mcp) repository is archived)
- OpenMemory: [README](https://github.com/mem0ai/openmemory/blob/main/README.md). OpenMemory used to be a local MCP memory server inside the Mem0 repository; it was [removed from there](https://github.com/mem0ai/mem0/pull/6530) in July 2026 and the name now belongs to the session-porting tool above.
- Supermemory: [README](https://github.com/supermemoryai/supermemory/blob/main/README.md)
- Zep: [README](https://github.com/getzep/zep/blob/main/README.md), [Graphiti README](https://github.com/getzep/graphiti/blob/main/README.md)
- claude-mem: [README](https://github.com/thedotmack/claude-mem/blob/main/README.md)
- Licences: each repository's licence as reported by GitHub, and the licence sections of the READMEs above.
