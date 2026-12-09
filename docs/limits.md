# Honest limits

Veilkeep keeps real names out of the files it stores and out of what it sends back to AI
apps. It does **not** make you anonymous to the AI vendor. This page says plainly what the
vendor still sees, with examples from the fake persona in
[`examples/`](../examples/data/core.md). For the full threat model, see
[Security and privacy](security.md).

## In one paragraph

Placeholders hide **names**, not **context**. Everything you type reaches the vendor of the
app you type it into, real names included. Every fact an app reads from Veilkeep reaches that
vendor too, with names swapped for placeholders but every other detail intact: ages, jobs,
amounts, routines, dates. Put enough of those details together and they can point to you or
to the people around you, with or without names.

## What the AI vendor sees

When you use an app connected to Veilkeep, its vendor receives:

| What | Example (fake persona) | Placeholders? |
|---|---|---|
| Everything you type in the chat | "Remember that Robin Example started at St. Example's hospital" | No: real names as you typed them |
| Topics the app reads | `{{PARTNER}} works at a hospital`, `Rent ~€1,150/month`, `{{CHILD_1}}, age 8` | Names only; every other detail is plain |
| The app's tool calls, including `new_names` and `keep` | `remember(topic="family", fact="{{PARTNER}} started at {{HOSPITAL}}", new_names={"HOSPITAL": "St. Example's"})` | No: the model writes the real value into the call |
| Search queries | `search("Robin")` (real names in a query match their placeholders) | No: the query is what the model wrote |
| Drafts you ask it to send with `write_for_real` | `Happy birthday, {{CHILD_1}}!` | Yes: the model writes with placeholders |
| What the tools answer | Facts and snippets with placeholders, "saved", a file location | Yes: tools never return vault values |

The model has to produce the tool call, so anything in it (a fact, a new name passed in
`new_names`, a value passed in `keep`) was generated on the vendor's side and is part of the
conversation there, under the vendor's retention policy. The same holds for search queries.
Veilkeep stores the placeholder, not the name, but it cannot take back what the model has
already seen.

## What does not reach the vendor through Veilkeep

- **Vault values from storage.** When an app reads a topic it gets `{{PARTNER}}`, not
  "Robin Example". A name you told one app last month is not re-sent to every app on every
  read. This is the main thing Veilkeep buys you.
- **Filled-in text.** `write_for_real` fills placeholders on your machine and puts the result
  in your clipboard or a file. The model gets only "copied to clipboard" or the file's path,
  never "Happy birthday, Sam Example!".
- **Private topics, for work apps.** Apps connected with `--work` never receive topics
  marked `private` (here `family` and `finance`) or vault values not marked `work: true`.
  See [what work mode guarantees](security.md#what-work-mode-guarantees-and-what-it-doesnt).

## Context still identifies

The fake persona's public and private topics hold no names at all. Read together, they say:

> Mid 40s, lives in `{{CITY_HOME}}` with `{{PARTNER}}` and `{{CHILD_1}}` (age 8). Product
> designer at `{{EMPLOYER}}` (retail). `{{PARTNER}}` works at a hospital. Rent about €1,150 a
> month, after-school club three days a week, student loan ending 2027.

That is a profile, not an anonymous record. Some ways it gets narrowed down:

- **You fill in a placeholder yourself.** Mention "the traffic in Springfield this morning" in
  any chat with the same vendor and `{{CITY_HOME}}` is no longer hidden from that vendor.
- **Rare combinations.** "Product designer at a retail company, partner at a hospital, one
  child of 8" fits many people in a big city and very few in a small town. The same goes for
  unusual jobs, hobbies or medical details.
- **The role in the placeholder.** `{{SISTER}}` and `{{CITY_SISTER}}` already say you have a
  sister and that she lives somewhere else. Role-based placeholders are meant to be readable;
  that is the trade-off.
- **Your account.** The vendor knows who pays for the account the app runs under. Veilkeep
  cannot hide your own identity from an app you are signed into.

## Matching is not perfect

Veilkeep replaces a stored value wherever it appears as a whole word, ignoring case, accents,
invisible characters (zero-width spaces, soft hyphens) and whether its words are separated by
spaces, line breaks, hyphens, dots, underscores or markdown emphasis. Anything that is not
the stored value in one of those forms can still be saved in the clear:

- **Other forms of a name.** Inflected forms (`Γιώργου` for a stored `Γιώργος`), nicknames
  and misspellings are not matched. Store each form you use as its own entry if it matters.
- **Look-alike letters.** Letters from another alphabet mixed into a name (a Cyrillic `о` in
  `Rоbin`, a Greek `Η` in `Ηarry`) are matched, and so is Turkish dotless `ı`. What is not
  matched: a name written *wholly* in another alphabet (`Кай` in Cyrillic for a stored `Kai`;
  this is what keeps Greek `και` from being replaced), look-alikes from other alphabets
  (Cherokee, Coptic, ...), look-alikes made of two characters (`rn` for `m`), and ASCII digits
  for letters (`B0b`). A letter that looks like two different Latin letters in capital and small
  form (Greek `Η`/`η`: `H` and `n`) matches either, but not both kinds within one name. The check
  below flags a capitalised word that mixes alphabets wherever it appears.
- **Markup inside a word.** `Rob**in** Example` is not replaced (the check below flags it).
- **Unstored details.** A name, email, phone number or IBAN that is not in the vault is caught
  only by a heuristic check when a fact is saved. It favours few false alarms, so it misses
  some names: a single first name at the start of a sentence, and names written in lowercase
  (`dinner with jane roe`).
- **Short values.** Values under three characters are never replaced, to avoid replacing
  parts of ordinary words.
- **Common words.** A stored value that is also an ordinary word (a name like "May") is
  replaced everywhere it appears.

`veilkeep check` finds stored values left in the topic files; `veilkeep check --fix` replaces
them. The [internal pre-review](review/internal-pre-review.md) lists every case probed, with
its result.

## What Veilkeep protects, and what it does not

| Veilkeep does | Veilkeep does not |
|---|---|
| Keep known real names out of the topic files, replacing them on every save | Hide what you type in a chat, or the values the model writes into tool calls |
| Stop real names being re-sent to apps every time they read your context | Hide details other than names: ages, jobs, places by description, amounts, dates |
| Fill real names into outgoing text on your machine only | Stop the vendor from linking placeholders to things you said elsewhere |
| Keep private topics away from apps connected with `--work` | Protect your files from apps that have shell or file access of their own |
| Log every tool call so you can see what was read and written | Control how long the vendor keeps your conversations |

The full list, including the vault, Windows and encryption, is in
[Security and privacy](security.md).

## Getting the most out of it

- **Say roles, not names, in chat.** "Remember that my partner started at a new hospital"
  saves the same fact as using the name, without sending the name.
- **Keep identifying details vague.** "Works in healthcare" instead of the ward and the
  hospital; "in a small town" instead of the town.
- **Connect work tools with `--work`**, and keep personal topics out of accounts your
  employer administers.
- **Check the vendor's settings**: turn off training on your conversations where the app
  offers it, and turn off the app's own memory so facts live in one place.
- **Read the access log** now and then (`veilkeep log`) to see which apps read which topics.
