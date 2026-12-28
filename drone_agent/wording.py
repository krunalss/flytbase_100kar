"""Small helpers for writing plain sentences."""

from __future__ import annotations

from datetime import date, datetime


def join_words(words: list[str]) -> str:
    """["a", "b", "c"] -> "a, b and c"."""
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]])) if words else ""


def count_of(number: int, noun: str) -> str:
    """(1, "person") -> "1 person", (3, "person") -> "3 people"."""
    plurals = {"person": "people", "entry": "entries", "bus": "buses"}
    return f"{number} {noun if number == 1 else plurals.get(noun, noun + 's')}"


def clock(moment: datetime | str) -> str:
    """09:10"""
    return f"{_moment(moment):%H:%M}"


def day_of(moment: date | datetime | str) -> str:
    """22 Dec"""
    if not isinstance(moment, date):
        moment = _moment(moment)
    return f"{moment.day} {moment:%b}"


def _moment(moment: datetime | str) -> datetime:
    return datetime.fromisoformat(moment) if isinstance(moment, str) else moment
