"""Compares one day with the patrol day before it: what is new, what is gone?

Only vehicles are compared. People change clothes, so we cannot say whether the worker we
see today is the one we saw yesterday.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time

from .store import Store
from .wording import day_of, join_words


@dataclass
class Changes:
    day: date
    before: date | None  # the patrol day it is compared with
    new: list[dict] = field(default_factory=list)  # never seen until this day
    back: list[dict] = field(default_factory=list)  # known, but not here the day before
    still_here: list[dict] = field(default_factory=list)
    not_seen: list[dict] = field(default_factory=list)  # here the day before, not on this day
    alerts: int = 0
    alerts_before: int = 0

    @property
    def text(self) -> str:
        if self.before is None:
            return f"{day_of(self.day)} is the first day on record, so there is nothing to compare."
        parts = [
            f"{title}: {join_words([item['label'] for item in items])}"
            for title, items in (
                ("New", self.new),
                ("Back again", self.back),
                ("Still here", self.still_here),
                ("Not seen again", self.not_seen),
            )
            if items
        ]
        alerts = f"Alerts: {self.alerts}, up from {self.alerts_before}"
        if self.alerts == self.alerts_before:
            alerts = f"Alerts: {self.alerts}, the same as before"
        elif self.alerts < self.alerts_before:
            alerts = f"Alerts: {self.alerts}, down from {self.alerts_before}"
        return f"Compared with {day_of(self.before)}: " + ". ".join([*parts, alerts]) + "."


def compare(store: Store, day: date) -> Changes:
    earlier = [other for other in store.days() if other < day]
    before = earlier[-1] if earlier else None
    changes = Changes(day, before, alerts=len(store.alerts(**whole_day(day))))
    if before is None:
        return changes
    changes.alerts_before = len(store.alerts(**whole_day(before)))
    today = {item["id"]: item for item in store.objects(object="vehicle", **whole_day(day))}
    then = {item["id"]: item for item in store.objects(object="vehicle", **whole_day(before))}
    first_seen = {card["id"]: card["first_seen"][:10] for card in store.cards(object="vehicle")}
    for id, item in today.items():
        if id in then:
            changes.still_here.append(item)
        elif first_seen[id] == day.isoformat():
            changes.new.append(item)
        else:
            changes.back.append(item)
    changes.not_seen = [item for id, item in then.items() if id not in today]
    return changes


def whole_day(day: date) -> dict[str, datetime]:
    """The start and end filters that cover one day."""
    return {
        "start": datetime.combine(day, time.min),
        "end": datetime.combine(day, time(23, 59, 59)),
    }
