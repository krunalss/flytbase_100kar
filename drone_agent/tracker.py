"""Follows people and vehicles from one frame to the next.

In the picture everything moves, because the drone moves. On the ground a parked car stays put.
So this tracker works with spots on the map: the same thing is close to where it just was.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from itertools import pairwise
from statistics import mean, median

from .camera import apart
from .models import Detection, Spot

TOP_SPEED = {"person": 3, "vehicle": 15}  # metres a second
WALKING, DRIVING = 0.5, 2
SLACK = 1.5  # metres that a spot can be off
SURE = 0.5  # it takes this much to start following something, and less to go on

# How long to wait for something that is out of view. A parked car is still there minutes later.
# A person may be too, but then it is up to the property memory to recognise them.
FORGET = {"person": timedelta(seconds=3), "vehicle": timedelta(seconds=1)}
FORGET_PARKED = timedelta(minutes=30)
GAP = timedelta(seconds=1)  # what was missed for no longer than this was there all the time


@dataclass
class Track:
    number: int
    kind: str
    sightings: list[tuple[datetime, Detection]] = field(default_factory=list)
    parked: bool = False

    @property
    def last_time(self) -> datetime:
        return self.sightings[-1][0]

    @property
    def home(self) -> Spot:
        """The middle of its spots, which is where a parked car stands."""
        return _middle(seen.spot for _, seen in self.sightings[:100])

    @property
    def is_real(self) -> bool:
        """One or two odd detections are not enough to put something in the memory."""
        sureness = [seen.confidence for _, seen in self.sightings]
        return len(sureness) >= 5 and mean(sureness) >= SURE

    def add(self, now: datetime, seen: Detection) -> None:
        seen.track = self.number
        self.sightings.append((now, seen))
        if now - self.sightings[0][0] >= timedelta(seconds=1):
            self.parked = self.activity(now) == "parked"

    def fill_gaps(self, moments: list[datetime]) -> None:
        """The detector can miss something in one picture and see it again in the next. Its place
        in between follows from the sightings before and after. `moments` are those of the video."""
        filled = []
        for (start, before), (end, after) in pairwise(self.sightings):
            if end - start <= GAP:
                for moment in moments[bisect_right(moments, start) : bisect_left(moments, end)]:
                    part = (moment - start) / (end - start)
                    filled.append((moment, _between(before, after, part)))
        self.sightings = sorted(self.sightings + filled, key=lambda it: it[0])

    def activity(self, moment: datetime) -> str:
        speed = self.speed(moment)
        if self.kind == "person":
            return "walking" if speed >= WALKING else "standing"
        return "driving" if speed >= DRIVING else "parked"

    def speed(self, moment: datetime) -> float:
        """Metres a second in the two seconds around a moment."""
        near = [it for it in self.sightings if abs(it[0] - moment) <= timedelta(seconds=1)]
        (start, first), (end, last) = near[0], near[-1]
        seconds = (end - start).total_seconds()
        return apart(first.spot, last.spot) / seconds if seconds else 0

    def distance(self, seen: Detection, now: datetime) -> float | None:
        """Metres from where it should be now, or None if this is too far away to be it."""
        unseen = now - self.last_time
        if seen.kind != self.kind or unseen > (FORGET_PARKED if self.parked else FORGET[self.kind]):
            return None
        reach = SLACK + (0 if self.parked else TOP_SPEED[self.kind] * unseen.total_seconds())
        distance = apart(self.home if self.parked else self.sightings[-1][1].spot, seen.spot)
        return distance if distance <= reach else None


class Tracker:
    def __init__(self):
        self.tracks: list[Track] = []
        self.drift: Spot = (0, 0)

    def follow(self, now: datetime, detections: list[Detection]) -> list[Detection]:
        """Number each detection with its track, and leave out what is too unsure to follow.

        The closest pairs are matched first, so a car is never mixed up with the one beside it.
        """
        self._correct_drift(now, detections)
        pairs = [
            (distance, track, seen)
            for track in self.tracks
            for seen in detections
            if (distance := track.distance(seen, now)) is not None
        ]
        for _, track, seen in sorted(pairs, key=lambda pair: pair[0]):
            if seen.track is None and track.last_time < now:
                track.add(now, seen)
        for seen in detections:
            if seen.track is None and seen.confidence >= SURE:
                self.tracks.append(Track(len(self.tracks) + 1, seen.kind))
                self.tracks[-1].add(now, seen)
        return [seen for seen in detections if seen.track is not None]

    def _correct_drift(self, now: datetime, detections: list[Detection]) -> None:
        """GPS can be a metre or two off. Parked cars show how much, because they stay put."""
        parked = [track for track in self.tracks if track.parked]
        errors = []
        for seen in detections:
            measured = seen.spot
            seen.spot = _minus(measured, self.drift)  # it hardly changes from frame to frame
            near = [(it.distance(seen, now), it.home) for it in parked if it.distance(seen, now)]
            if near:
                errors.append((measured, min(near)[1]))
        if errors:
            before, self.drift = self.drift, _middle(_minus(spot, home) for spot, home in errors)
            for seen in detections:
                seen.spot = _minus(seen.spot, _minus(self.drift, before))


def _between(before: Detection, after: Detection, part: float) -> Detection:
    """`part` runs from 0, just like the sighting before, to 1, just like the one after."""

    def mix(start: tuple, end: tuple) -> tuple:
        return tuple(a + (b - a) * part for a, b in zip(start, end))

    return replace(
        before,
        box=mix(before.box, after.box),
        spot=mix(before.spot, after.spot),
        confidence=min(before.confidence, after.confidence),
    )


def _middle(spots: Iterable[Spot]) -> Spot:
    across, up = zip(*spots)
    return median(across), median(up)


def _minus(a: Spot, b: Spot) -> Spot:
    return a[0] - b[0], a[1] - b[1]
