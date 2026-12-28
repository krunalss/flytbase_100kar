"""The agent: takes telemetry and frames in time order, and remembers, logs and alerts."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime

from .memory import PropertyMemory
from .models import Alert, Card, Event, Frame, Telemetry
from .parser import parse
from .rules import Rules
from .settings import Settings
from .store import Store

UNKNOWN_ZONE = "unknown zone"


@dataclass
class Result:
    """What the agent did with one input."""

    source: Telemetry | Frame
    zone: str
    cards: list[Card] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    alerts: list[Alert] = field(default_factory=list)


class SecurityAgent:
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.memory = PropertyMemory(settings, store)
        self.rules = Rules(settings, store)
        self.telemetry: Telemetry | None = None

    def run(self, feed: Iterable[Telemetry | Frame]) -> Iterator[Result]:
        for item in feed:
            yield self.on_frame(item) if isinstance(item, Frame) else self.on_telemetry(item)

    def on_telemetry(self, reading: Telemetry) -> Result:
        self.telemetry = reading
        zone = self.settings.zone_at(reading.lat, reading.lon)
        self.store.add_telemetry(reading, zone)
        alerts = self.rules.check_drone(reading)
        self.store.commit()
        return Result(reading, zone or UNKNOWN_ZONE, alerts=alerts)

    def on_frame(self, frame: Frame) -> Result:
        detections = frame.detections
        if detections is None:
            detections = parse(frame.description, self.settings.zones)
        reading = self._recent_telemetry(frame.time)
        drone_zone = self.settings.zone_at(reading.lat, reading.lon) if reading else None
        named_zone = next((seen.zone for seen in detections if seen.zone), None)
        result = Result(frame, drone_zone or named_zone or UNKNOWN_ZONE)
        self.store.add_frame(frame, result.zone, reading)

        taken: set[str] = set()
        for seen in detections:
            zone = seen.zone or result.zone  # what the frame says beats where the drone is
            card, event = self.memory.observe(seen, frame, zone, taken)
            result.cards.append(card)
            if event:
                result.events.append(event)
            result.alerts += self.rules.check_sighting(card, seen.activity, zone, frame)
        self.store.add_words(frame.id, _search_text(frame, result.zone, result.cards))
        self.store.commit()
        return result

    def _recent_telemetry(self, moment: datetime) -> Telemetry | None:
        """The latest reading, unless it is too old to say where this frame was taken."""
        reading = self.telemetry
        if reading and moment - reading.time <= self.settings.telemetry_max_age:
            return reading
        return None


def _search_text(frame: Frame, zone: str, cards: list[Card]) -> str:
    """The words a frame can be found by: its description, its place and its objects."""
    objects = " ".join(f"{card.label} {card.type}" for card in cards)
    return f"{frame.description} {zone} {objects}"
