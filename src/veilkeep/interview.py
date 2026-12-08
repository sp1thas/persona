"""The `interview` MCP prompt: a guided conversation that fills the topics through `remember`.

It is a prompt, not a tool: the server still has exactly five tools. The app receives these
instructions, asks the user questions topic by topic and saves every answer with the normal
`remember` tool, so tokenising and candidate detection apply as for any other fact.

The outline comes from the bundled templates (core.md and topics/*.md), never from the
user's files, so building the prompt reads no personal data. Work servers only offer the
templates that are not `private: true`.
"""

from __future__ import annotations

from dataclasses import dataclass

from veilkeep import store
from veilkeep.scaffold import TEMPLATES, topic_templates


@dataclass(frozen=True)
class Outline:
    name: str
    description: str
    sections: list[str]
    private: bool


def _outline(name: str, text: str) -> Outline:
    meta, body = store.parse(text)
    sections = [line[3:].strip() for line in body.splitlines() if line.startswith("## ")]
    return Outline(name, str(meta.get("description", "")), sections,
                   name != store.CORE and bool(meta.get("private", False)))


def outlines(*, work: bool = False) -> list[Outline]:
    """Core first, then the topic templates; work mode drops private ones."""
    found = [_outline(store.CORE, (TEMPLATES / "core.md").read_text(encoding="utf-8"))]
    found += [_outline(n, (TEMPLATES / "topics" / f"{n}.md").read_text(encoding="utf-8")) for n in topic_templates()]
    return [o for o in found if not (work and o.private)]


CORE_DESCRIPTION = "A short overview: generalised facts about the user, how they like to communicate, values, current focus."

SAVING_PERSONAL = """\
How to save answers:
- After each answer, call remember(topic=..., fact=..., section=...) once per lasting fact.
  One short fact per call, in the user's words, using an existing section of the topic.
- Never put a real name, place, email, phone number, account number or other identifier in
  the fact. Write a role-based placeholder instead, such as {{PARTNER}}, {{CHILD_1}},
  {{EMPLOYER}}, {{CITY_HOME}} or {{BANK_MAIN}}, and pass the real value in new_names, e.g.
  remember(topic="family", section="Partner", fact="{{PARTNER}} works as a nurse",
           new_names={"PARTNER": "<the name the user gave>"}).
  The real value goes to the user's vault on their machine; you will only see the placeholder.
- Placeholders that already exist (see read_persona) are reused automatically: if the user
  mentions a name that is already saved, it is replaced with its placeholder for you.
- If remember answers "Not saved" because the fact still contains something that looks like
  a name, email, phone number or IBAN, nothing was saved. For each personal one, use a
  placeholder plus new_names. For one that is not personal (a public place, a brand, a
  product, a public figure), repeat the call with keep=["<that value>"] to save it as written.
- Generalise where you can ("late 30s", "lives in a large city") instead of exact details.
"""

SAVING_WORK = """\
How to save answers:
- After each answer, call remember(topic=..., fact=..., section=...) once per lasting fact.
  One short fact per call, in the user's words, using an existing section of the topic.
- This is a work app: it can't add new names (new_names is refused here) and can't open
  private topics. Keep facts generic and free of real names, places, emails, phone numbers
  and identifiers ("works at a mid-size software company", not the company's name).
  Placeholders that already exist (see read_persona) may be used as they are.
- If remember answers "Not saved" because the fact still contains something that looks like
  a name, email, phone number or IBAN, rephrase it without that detail. If it is not personal
  (a public place, a brand, a product, a public tool), repeat the call with
  keep=["<that value>"] to save it as written. Personal names can be added later from a
  personal app (new_names there).
"""


def _topic_block(o: Outline) -> str:
    description = o.description or (CORE_DESCRIPTION if o.name == store.CORE else "")
    lines = [f"### {o.name}" + (" (private)" if o.private else "")]
    if description:
        lines.append(description)
    if o.sections:
        lines.append("Sections: " + "; ".join(o.sections))
    if len(lines) == 1:
        lines.append("A topic of the user's own: ask open questions about it.")
    return "\n".join(lines)


def text(topic: str = "", *, work: bool = False) -> str:
    """The instructions the app receives when the user picks the `interview` prompt."""
    available = outlines(work=work)
    if topic.strip():
        name = store.topic_name(topic)
        chosen = [o for o in available if o.name == name]
        if not chosen and work and name in {o.name for o in outlines()}:
            return (f"The {name!r} topic is private, so this work app can't interview for it. "
                    "Tell the user to run the interview from a personal app instead, or choose one of: "
                    + ", ".join(o.name for o in available) + ".")
        if not chosen:  # a topic of the user's own: ask about it in general
            chosen = [Outline(name, "", [], False)]
        scope = f"Interview the user about one topic: {name}."
    else:
        chosen = available
        scope = "Interview the user to fill in their Veilkeep persona, one topic at a time, in this order."

    parts = [
        "You are helping the user fill in Veilkeep, the personal context their AI apps read. "
        + scope,
        """\
How to run the interview:
- First call read_persona() (and read_persona(topic=...) for the topic you are on) to see
  what is already saved. Don't ask about things that are already there.
- Ask two or three short questions at a time, topic by topic, section by section. Say which
  topic you are on. The user can skip any question or topic, or stop at any time.
- Only save what the user actually says. Don't invent, guess or embellish facts.
- Ask only for what helps an AI app give better answers; for sensitive topics (health,
  money) keep it to what the user wants to share.
- After each topic, tell the user in one line what you saved, then move on.""",
        (SAVING_WORK if work else SAVING_PERSONAL).strip(),
        "Topics:\n\n" + "\n\n".join(_topic_block(o) for o in chosen),
        "When you are done, summarise which topics now have facts and remind the user they can "
        "edit the files directly or say \"remember that ...\" at any time.",
    ]
    return "\n\n".join(parts)
