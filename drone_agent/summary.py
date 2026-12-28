"""One sentence that sums up the video.

Groq writes it from facts that are already in the index, never from the raw video. If the
sentence contains a time that is not in those facts, or Groq cannot be reached, a sentence
built from the same facts is used instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .ai import AIUnavailable, Groq
from .store import Store
from .wording import count_of, day_of, join_words, names, period, times_in_words

INSTRUCTIONS = """You tell the owner of a property what a drone patrol saw, in ONE sentence of at
most 50 words. Start with the most serious alerts and their day, or say that nothing unusual
happened if there are none. End with the normal activity in a few words. Use only the facts given,
and copy times exactly as HH:MM. Write a complete, natural sentence, the way you would say it out
loud. Example about another property: "On 3 Mar someone tried the side door at 02:14 and ran off
when the drone came closer, and otherwise it was a normal day with two deliveries." """

SEVERITY = {"high": 0, "medium": 1, "low": 2}


@dataclass
class Summary:
    text: str
    written_by: str  # "Groq" or "index"


def summarise(store: Store, property_name: str, ai: Groq | None = None, **between) -> Summary:
    """Sum up everything in the index, or what lies between `start` and `end`."""
    facts = collect_facts(store, property_name, **between)
    if ai:
        try:
            text = ai.ask(INSTRUCTIONS, facts)
        except AIUnavailable:
            pass
        else:
            if _is_sound(text, facts):
                return Summary(text, "Groq")
    return Summary(_built_in(store, property_name, **between), "index")


def collect_facts(store: Store, property_name: str, **between) -> str:
    """What the index knows, in a few lines: alerts first, then vehicles and people."""
    frames = store.frames(**between)
    objects = store.objects(**between)
    lines = [f"Property: {property_name}"]
    if frames:
        when = period(frames[0]["time"], frames[-1]["time"])
        lines.append(f"Video: {count_of(len(frames), 'frame')}, {when}")
    alerts = sorted(store.alerts(**between), key=lambda alert: SEVERITY[alert["severity"]])
    if not alerts:
        lines.append("No alerts.")
    for alert in alerts:
        lines.append(f"{alert['severity'].capitalize()} alert, {day_of(alert['time'])}:")
        lines.append(f"  {alert['text']} {alert['context']}")

    for title, kind in (("Vehicle", "vehicle"), ("Person", "person")):
        found = [item for item in objects if item["kind"] == kind]
        if len(found) > 12:
            lines.append(f"{count_of(len(found), kind)}: {names(found)}")
        else:
            lines += [f"{title}: {_fact(store, item, **between)}" for item in found]
    return "\n".join(lines)


def _fact(store: Store, item: dict, **between) -> str:
    """ "White delivery van, seen 21 Dec 08:02 to 17:00, entered once"."""
    events = store.events(card_id=item["id"], **between)
    entries = [event for event in events if event["kind"] == "entered"]
    line = f"{item['label']}, seen {period(item['first'], item['last'])}"
    if entries:
        line += f", entered {times_in_words(len(entries))}"
    if any(event["kind"] == "passed" for event in events):
        line += ", only passed by"
    return line


def _is_sound(text: str, facts: str) -> bool:
    """Is it one sentence, with no times of its own?"""
    one_sentence = len(re.findall(r"[.!?](?:\s|$)", text)) == 1 and len(text.split()) <= 60
    return one_sentence and times_are_known(text, facts)


def times_are_known(text: str, facts: str) -> bool:
    """Is every time in the text also in the facts? A model that makes things up fails this."""
    return all(time in facts for time in re.findall(r"\b\d{1,2}:\d{2}\b", text))


def _built_in(store: Store, property_name: str, **between) -> str:
    alerts = store.alerts(**between)
    if not store.frames(**between):
        return f"There is no video of {property_name} for this period."
    text = f"The drone saw {_how_many(store.objects(**between))} at {property_name}"
    if not alerts:
        return f"{text} and raised no alerts."
    worst = [alert for alert in alerts if alert["severity"] == "high" and alert["card_id"]]
    highlights = [alert["text"].rstrip(".") for alert in (worst or alerts)[:3]]
    return (
        f"{text} and raised {count_of(len(alerts), 'alert')}, above all: {'; '.join(highlights)}."
    )


def _how_many(objects: list[dict]) -> str:
    """ "5 vehicles and 10 people"."""
    people = sum(item["kind"] == "person" for item in objects)
    found = ((len(objects) - people, "vehicle"), (people, "person"))
    return join_words([count_of(number, noun) for number, noun in found if number]) or "nobody"
