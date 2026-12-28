"""The small data types that move through the agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

Box = tuple[float, float, float, float]  # left, top, right, bottom: parts of the picture, 0 to 1
Spot = tuple[float, float]  # metres to the right and up from the dock, on the property map


@dataclass(frozen=True)
class Telemetry:
    """One reading from the drone."""

    time: datetime
    lat: float
    lon: float
    altitude_m: float
    battery_pct: float | None = None  # real footage may not record it
    heading: float | None = None  # where the front points: 0 is north and 90 is east


@dataclass
class Detection:
    """One person or vehicle in one frame, before we know if we have seen it before."""

    kind: str  # "person" or "vehicle"
    type: str  # "person", "truck", "van", "car", ...
    name: str  # the word used for it: "pickup truck", "sedan", "worker"
    colour: str | None = None
    model: str | None = None  # "Ford F150"
    clothing: str | None = None  # "dark hoodie"
    activity: str | None = None  # "entering", "leaving", "parked", "standing", ...
    zone: str | None = None  # set when the frame itself names the place
    track: int | None = None  # set by the tracker on real footage
    confidence: float | None = None
    box: Box | None = None
    spot: Spot | None = None  # worked out from the box and the telemetry

    @property
    def label(self) -> str:
        return make_label(self.kind, self.name, self.colour, self.model, self.clothing)


@dataclass
class Frame:
    """One video frame: a sentence in the simulation, or an image with detections."""

    id: int
    time: datetime
    description: str = ""
    image: str | None = None
    described_by: str | None = None  # "Groq" when a vision model wrote the description
    detections: list[Detection] | None = None  # None means "read them from the description"


@dataclass
class Card:
    """Property memory: the history card of one person or vehicle."""

    id: str  # "V1" for vehicles, "P1" for people
    kind: str
    type: str
    name: str
    colour: str | None
    model: str | None
    clothing: str | None
    first_seen: datetime
    last_seen: datetime
    zone: str
    zone_since: datetime
    on_site: bool = False
    sightings: int = 0
    track: int | None = None
    spot: Spot | None = None

    @property
    def label(self) -> str:
        return make_label(self.kind, self.name, self.colour, self.model, self.clothing)


@dataclass
class Event:
    """One line in the log, such as "Blue Ford F150 spotted at garage, 12:00."."""

    time: datetime
    kind: str  # "entered", "left", "passed" or "spotted"
    zone: str
    card_id: str
    text: str
    frame_id: int
    id: int | None = None


@dataclass
class Alert:
    time: datetime
    rule: str
    severity: str  # "high", "medium" or "low"
    subject: str  # who or what it is about, used to avoid repeats
    text: str
    reason: str
    recommendation: str
    zone: str | None = None
    card_id: str | None = None
    context: str = ""
    frames: list[int] = field(default_factory=list)
    last_time: datetime | None = None
    id: int | None = None


def make_label(
    kind: str, name: str, colour: str | None, model: str | None, clothing: str | None
) -> str:
    """ "Blue Ford F150", "White delivery van", "Person in dark hoodie"."""
    if kind == "person":
        words = f"{name} in {clothing}" if clothing else name
    else:
        words = " ".join(part for part in (colour, model or name) if part)
    return words[0].upper() + words[1:]
