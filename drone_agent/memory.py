"""Property memory: a history card for each person and vehicle.

This is what lets the agent say "entered twice today" instead of treating every
frame as new. Each detection is matched to an existing card, or starts a new one.
"""

from __future__ import annotations

from datetime import datetime

from .camera import apart
from .models import Card, Detection, Event, Frame
from .settings import Settings
from .store import Store

WALKING_PACE = 2  # metres a second
SAME_SPOT = 3  # metres between two spots of a parked car, because GPS is never exact


class PropertyMemory:
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.cards = store.load_cards()  # so a restart does not forget anything

    def observe(
        self, seen: Detection, frame: Frame, zone: str, taken: set[str]
    ) -> tuple[Card, Event | None]:
        """Match one detection to a card, update the card, and return a log event if there is news.

        `taken` holds the cards already matched in this frame: one card cannot be in two places.
        """
        now = frame.time
        card, matched_on = self._find(seen, now, taken)
        is_new = card is None
        if is_new:
            card = self._new_card(seen, now, zone)
        elif self._is_on_the_border(card, seen):
            zone = card.zone  # do not report a move for a step across a line on the map
        taken.add(card.id)

        away = now - card.last_seen
        moved = zone != card.zone
        if moved or away > self.settings.loiter_max_gap:
            card.zone_since = now
        news = self._update_visit(card, seen.activity, zone, now)
        if news is None and (is_new or moved or away >= self.settings.relog_after):
            place = self.settings.zone(zone)
            news = "passed" if place and place.public else "spotted"

        self._learn_details(card, seen)
        card.zone, card.last_seen = zone, now
        card.track, card.spot = seen.track, seen.spot
        card.sightings += 1
        self.store.save_card(card)
        self.store.add_sighting(frame, card, seen, zone, matched_on)
        if news is None:
            return card, None
        where = {"spotted": f"at {zone}", "passed": f"by on the {zone}"}
        text = f"{card.label} {news} {where.get(news, f'through {zone}')}, {now:%H:%M}."
        return card, self.store.add_event(Event(now, news, zone, card.id, text, frame.id))

    def follows(self, seen: Detection) -> bool:
        """Is it something that the tracker followed here from an earlier frame?"""
        return seen.track is not None and any(it.track == seen.track for it in self.cards.values())

    def _find(self, seen: Detection, now: datetime, taken: set[str]) -> tuple[Card | None, str]:
        """The best matching card, and what it matched on, such as "truck, blue"."""
        candidates = [c for c in self.cards.values() if c.id not in taken and c.kind == seen.kind]
        if self.follows(seen):  # on real footage the tracker already knows who is who
            card = next((c for c in candidates if c.track == seen.track), None)
            return card, "track" if card else "new"

        best, best_score, matched_on = None, (-1, datetime.min), "new"
        for card in candidates:
            if card.kind == "person" and now - card.last_seen > self.settings.person_memory:
                continue
            if not _could_be_there(card, seen, now):
                continue
            shared = shared_details(card, seen)
            if shared is not None and (len(shared), card.last_seen) > best_score:
                best, best_score = card, (len(shared), card.last_seen)
                matched_on = ", ".join(shared) or "no details"
        return best, matched_on

    def _new_card(self, seen: Detection, now: datetime, zone: str) -> Card:
        letter = "P" if seen.kind == "person" else "V"
        number = 1 + sum(card.kind == seen.kind for card in self.cards.values())
        card = Card(
            id=f"{letter}{number}",
            kind=seen.kind,
            type=seen.type,
            name=seen.name,
            colour=seen.colour,
            model=seen.model,
            clothing=seen.clothing,
            first_seen=now,
            last_seen=now,
            zone=zone,
            zone_since=now,
        )
        self.cards[card.id] = card
        return card

    def _update_visit(
        self, card: Card, activity: str | None, zone: str, now: datetime
    ) -> str | None:
        """Open or close a visit. Returns "entered", "left" or None."""
        place = self.settings.zone(zone)
        if place is not None and place.public:
            return None  # it only passes by, so this is not a visit
        at_entrance = place is not None and place.entrance
        just_seen = card.sightings > 0 and now - card.last_seen <= self.settings.revisit_gap

        if at_entrance and activity == "entering":
            if card.on_site and just_seen:
                return None  # the same entry, seen again in the next frame
            self.store.end_visit(card.id, card.last_seen)  # in case we missed the exit
            self.store.start_visit(card.id, now, entry_seen=True)
            card.on_site = True
            return "entered"
        if at_entrance and activity == "leaving":
            if not card.on_site and just_seen:
                return None  # the same exit, seen again in the next frame
            if not card.on_site:
                self.store.start_visit(card.id, now, entry_seen=False)
            self.store.end_visit(card.id, now)
            card.on_site = False
            return "left"
        if not at_entrance and not card.on_site:
            self.store.start_visit(card.id, now, entry_seen=False)  # it came in unseen
            card.on_site = True
        return None

    def _is_on_the_border(self, card: Card, seen: Detection) -> bool:
        zone = self.settings.zone(card.zone)
        return seen.spot is not None and zone is not None and zone.contains(*seen.spot, margin=1)

    @staticmethod
    def _learn_details(card: Card, seen: Detection) -> None:
        """A closer look can add details: "Truck" becomes "Blue Ford F150"."""
        card.colour = card.colour or seen.colour
        card.model = card.model or seen.model
        card.clothing = card.clothing or seen.clothing
        if _specific_name(card) is None:
            card.name = seen.name
        if card.type == "vehicle":
            card.type = seen.type


def _could_be_there(card: Card, seen: Detection, now: datetime) -> bool:
    """Real cars often look the same, so a car also has to stand where we saw it last."""
    if card.spot is None or seen.spot is None:
        return True
    walked = WALKING_PACE * (now - card.last_seen).total_seconds() if card.kind == "person" else 0
    return apart(card.spot, seen.spot) <= SAME_SPOT + walked


def shared_details(card: Card, seen: Detection) -> list[str] | None:
    """The details both have in common, or None when they cannot be the same.

    One contradiction rules a match out. So does having nothing in common, unless neither
    has any details. A stranger is therefore never taken for the security guard.
    """
    shared = []
    ours, theirs = _details(card), _details(seen)
    for a, b in zip(ours, theirs):
        if a and b:
            if a not in b and b not in a:  # "blue" fits "dark blue"
                return None
            shared.append(b)
    if not shared and (any(ours) or any(theirs)):
        return None
    return shared


def _details(thing: Card | Detection) -> tuple[str | None, ...]:
    general_type = thing.type if thing.type not in ("person", "vehicle") else None
    return general_type, _specific_name(thing), thing.colour, thing.model, thing.clothing


def _specific_name(thing: Card | Detection) -> str | None:
    """The name, unless it says no more than the type: "sedan" adds detail, "car" does not."""
    return thing.name if thing.name not in ("person", "vehicle", thing.type) else None
