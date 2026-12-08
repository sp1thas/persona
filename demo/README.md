# Demo

![Veilkeep demo](veilkeep-demo.gif)

A reproducible terminal recording of the work/private split, made with
[vhs](https://github.com/charmbracelet/vhs). It uses only the **fake** example persona in
`examples/`, copied to a fresh temp folder; no real configuration is ever read.

| File | What it is |
|---|---|
| `demo.tape` | The vhs script (under 60 seconds) |
| `setup.sh` | Copies `examples/` to a temp folder, points `VEILKEEP_DATA_DIR`, `VEILKEEP_VAULT_DIR`, `VEILKEEP_STATE_DIR` and `VEILKEEP_CONFIG` at it, and defines `vk` |
| `vk.py` | A tiny MCP client: starts `veilkeep-mcp` (or `veilkeep-work-mcp` with `--work`) over stdio, calls one tool and prints the reply, which is exactly what an AI app receives. It refuses to run unless all four variables point inside the temp folder |
| `veilkeep-demo.gif` | The rendered recording, embedded in the README and in [docs/what-the-vendor-sees.md](../docs/what-the-vendor-sees.md) |

`tests/test_demo.py` runs the same steps, so the story can't silently drift from the code.

## Re-render the GIF

Locally (macOS: `brew install vhs`; it pulls in `ttyd` and `ffmpeg`), from the repo root:

```sh
uv sync
vhs demo/demo.tape        # writes demo/veilkeep-demo.gif; keep it under 2 MB
```

Or in CI: the **Demo GIF** workflow renders it on every pull request that touches `demo/`
or `examples/`, and on manual dispatch (Actions → Demo GIF → Run workflow). Download the
`veilkeep-demo` artifact and commit it as `demo/veilkeep-demo.gif`.

## Try it by hand

```sh
source demo/setup.sh                 # bash or zsh, from the repo root; cds into the temp folder
vk read family                       # personal app: sees the private topic
vk --work read family                # work app: "There is no topic 'family'."
vk remember family "Robin Example's birthday is 12 May"
grep birthday data/topics/family.md  # {{PARTNER}}'s birthday is 12 May
vk write "Happy birthday {{PARTNER}}! Love, {{CHILD_1}}" card
cat state/outbox/card.txt            # Happy birthday Robin Example! Love, Sam Example
```

## Shot list for a future real video (about 60 seconds)

Use the fake persona throughout (a fresh `demo/setup.sh` folder connected to the apps).
Never record a real profile, real app history or a real menu bar.

| # | Time | Shot | On screen | Voice-over / caption |
|---|---|---|---|---|
| 1 | 0:00-0:05 | Title | "Veilkeep: one personal context for all your AI apps" | "Your AI apps keep asking who you are. Tell them once." |
| 2 | 0:05-0:15 | Claude Desktop (personal) | Ask "What do you know about my family?"; the answer uses `read_persona(family)` | "Personal apps read your private topics..." |
| 3 | 0:15-0:23 | Cursor connected with `--work` | Ask the same; it answers that there is no family topic | "...work apps get a separate server where those topics don't exist." |
| 4 | 0:23-0:35 | Claude Desktop, then the file | Say "Remember that Robin Example's birthday is 12 May"; cut to `topics/family.md` in an editor showing `{{PARTNER}}'s birthday is 12 May` | "Real names are swapped for placeholders before anything is saved." |
| 5 | 0:35-0:40 | The vault | `vault/tokens.yaml` with `PARTNER: Robin Example` | "The real values stay in a vault on your machine." |
| 6 | 0:40-0:52 | Claude Desktop, then a mail draft | "Draft a birthday card to my partner"; the model calls `write_for_real`; paste into a mail draft showing the real names | "When you write to a real person, names are filled in locally. The model never sees them." |
| 7 | 0:52-0:60 | End card | `uv tool install veilkeep` / `veilkeep init` / `veilkeep connect --all`, repo URL | "Plain markdown in a folder you own. Open source." |

Notes: record at 1920x1080, enlarge app fonts, hide notifications and other apps, and
caption the honest caveat from [what the vendor sees](../docs/what-the-vendor-sees.md):
what you type in a chat still reaches the vendor as typed.
