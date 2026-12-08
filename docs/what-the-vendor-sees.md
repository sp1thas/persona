# What the AI vendor sees

![Veilkeep demo: a personal app reads a private topic, a work app can't, a real name is saved as a placeholder, and write_for_real fills the placeholders locally](https://raw.githubusercontent.com/sp1thas/veilkeep/main/demo/veilkeep-demo.gif)

Every example below uses the fake persona in [`examples/`](../examples/) (the demo above
runs it too; see [`demo/`](../demo/)). Its vault maps:

| Placeholder | Real value (only in `vault/tokens.yaml`, on your devices) |
|---|---|
| `{{PARTNER}}` | Robin Example |
| `{{CHILD_1}}` | Sam Example |
| `{{EMPLOYER}}` | Acme Analytics |
| `{{CITY_HOME}}` | Springfield |

"The vendor" is whoever runs the model behind your app (Anthropic, OpenAI, Cursor, ...).
It receives your chat messages and whatever Veilkeep's tools return to the app. It never
receives the vault.

## Side by side

| Step | What you type | What is stored (topic files, synced) | What the vendor receives |
|---|---|---|---|
| Save a fact with a known name | "Remember that Robin Example's birthday is 12 May" | `- {{PARTNER}}'s birthday is 12 May` in `topics/family.md` | Your message as typed (including "Robin Example"), then the tool reply `Saved to family › Notes: {{PARTNER}}'s birthday is 12 May` |
| Save a fact with a new name | "My sister Alex Sample visits on Sundays" (the app passes `new_names: {SISTER: Alex Sample}`) | `- My sister {{SISTER}} visits on Sundays`; `SISTER: Alex Sample` is added to the vault | Your message as typed, then `Saved to family › Notes: My sister {{SISTER}} visits on Sundays` |
| A later chat, days after | "What should I get my partner for her birthday?" | (nothing new) | Your message, plus `read_persona` results: `{{PARTNER}} works at a hospital`, `{{PARTNER}}'s birthday is 12 May`. No real names |
| Write to a real person | "Draft a birthday card to my partner, signed by our kid" | (nothing; the filled text goes to the clipboard or `state/outbox/`) | The model writes `Happy birthday {{PARTNER}}! Love, {{CHILD_1}}` and calls `write_for_real`; the reply is only `Done: the text with real names is in ...` followed by "the clipboard" or a file path. The filled text, `Happy birthday Robin Example! Love, Sam Example`, never goes back to the model |
| A work app asks about family | "Anything I should know about my family this week?" (in an app connected with `--work`) | (nothing) | `There is no topic 'family'.` Private topics are answered exactly like topics that don't exist, and private vault names are never matched or filled |

## What this means

- **Stored and re-sent text is pseudonymized.** Topic files, and therefore every later
  `read_persona` or `search` reply, carry placeholders instead of known names.
- **Your own message is not.** What you type goes to the vendor as typed. If you write
  "Robin Example", the vendor sees "Robin Example" in that message. Placeholders protect
  what is stored and re-sent later, not the message itself. You can type "my partner"
  instead, and the app can use `{{PARTNER}}`.
- **Context still identifies.** "{{PARTNER}} works at a hospital in {{CITY_HOME}}" hides
  two names, not the facts around them. This is pseudonymization, not anonymization.
- **Work apps get less.** A `--work` app sees only public topics and vault entries marked
  `work: true`, so it can't read or fill private names at all.

See [security.md](security.md) for the full list of what is and isn't protected.
