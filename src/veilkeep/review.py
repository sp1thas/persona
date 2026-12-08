"""`veilkeep review`: list, accept or reject the facts waiting in "To review" sections.

With `review_saves = true` in config.toml, `remember` from apps queues facts in the topic's
"## To review" section under "### <section>" (see store.add_review_fact). Accepting moves a
fact to that section (re-tokenised with the current vault), rejecting deletes it. Bullets in
"To review" without a "### section" heading go to the default section. Every decision runs
inside `store.write_lock` and is recorded in the change log, so `veilkeep undo` can revert it.
"""

from __future__ import annotations

from veilkeep import store
from veilkeep.config import Paths
from veilkeep.store import VeilkeepError
from veilkeep.vault import Vault


def pending(paths: Paths) -> list[dict]:
    """Queued facts across all topics, numbered from 1 in topic order."""
    found: list[dict] = []
    for name in store.topic_names(paths.data_dir):
        topic = store.load(paths.data_dir, name)
        for item in store.review_items(topic.body):
            found.append({"n": len(found) + 1, "topic": name, "section": item.target or store.DEFAULT_SECTION,
                          "target": item.target, "text": item.text})
    return found


def decide(paths: Paths, numbers: list[int] | None, *, accept: bool) -> list[dict]:
    """Accept or reject the queued facts with these numbers (None: all of them)."""
    with store.write_lock(paths.state_dir), store.recording(paths.state_dir, "review"):
        queue = pending(paths)
        if not queue:
            raise VeilkeepError("nothing is waiting for review")
        if numbers is None:
            chosen = queue
        else:
            wrong = sorted({n for n in numbers if not 1 <= n <= len(queue)})
            if wrong:
                raise VeilkeepError(f"no queued fact numbered {', '.join(map(str, wrong))}; run `veilkeep review` to see the list")
            chosen = [entry for entry in queue if entry["n"] in set(numbers)]
        vault = Vault(paths.vault_file)
        done = []
        for name in dict.fromkeys(entry["topic"] for entry in chosen):
            topic = store.load(paths.data_dir, name)
            for entry in (e for e in chosen if e["topic"] == name):
                item = next(i for i in store.review_items(topic.body) if (i.target, i.text) == (entry["target"], entry["text"]))
                topic.body = store.take_review_item(topic.body, item)
                outcome = "rejected"
                if accept:
                    text, _ = vault.tokenize(entry["text"])
                    try:
                        topic.body = store.add_fact(topic.body, entry["section"], text)
                        outcome = "accepted"
                    except VeilkeepError:
                        outcome = "already saved"  # an identical fact is there: just drop the queued copy
                done.append({**entry, "outcome": outcome})
            store.save(topic)
        return done
