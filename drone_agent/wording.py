"""Small helpers for writing plain sentences."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime


def join_words(words: list[str]) -> str:
    """["a", "b", "c"] -> "a, b and c"."""
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]])) if words else ""


def count_of(number: int, noun: str) -> str:
    """(1, "person") -> "1 person", (3, "person") -> "3 people"."""
    plural = {"person": "people", "bus": "buses"}.get(noun, f"{noun}s")
    return f"{number} {noun if number == 1 else plural}"


def times_in_words(number: int) -> str:
    return "once" if number == 1 else f"{number} times"


def clock(moment: datetime | str) -> str:
    """09:10"""
    return f"{_moment(moment):%H:%M}"


def day_of(moment: date | datetime | str) -> str:
    """22 Dec"""
    if not isinstance(moment, date):
        moment = _moment(moment)
    return f"{moment.day} {moment:%b}"


def period(first: datetime | str, last: datetime | str) -> str:
    """ "22 Dec 09:10 to 14:15"."""
    start = f"{day_of(first)} {clock(first)}"
    if (day_of(first), clock(first)) == (day_of(last), clock(last)):
        return start
    end = clock(last) if day_of(first) == day_of(last) else f"{day_of(last)} {clock(last)}"
    return f"{start} to {end}"


def names(objects: list[dict]) -> str:
    """ "2 white hatchbacks and blue lorry", "worker in yellow vest (2 times)".

    Two people with the same name may be one person who came back, so they are not added up.
    """
    counts = Counter((it["kind"], it["label"][0].lower() + it["label"][1:]) for it in objects)
    nameless = counts.pop(("person", "person"), 0)
    found = []
    for (kind, name), number in counts.items():
        many = count_of(number, name) if kind == "vehicle" else f"{name} ({number} times)"
        found.append(name if number == 1 else many)
    return join_words(found + [f"{nameless} without details"] * bool(nameless))


def _moment(moment: datetime | str) -> datetime:
    return datetime.fromisoformat(moment) if isinstance(moment, str) else moment
