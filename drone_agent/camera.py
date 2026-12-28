"""Works out where on the ground something in the picture is, and how big it really is.

The camera looks straight down, so the middle of the picture is the spot below the drone. The
rest follows from the drone's height and the direction it faces.
"""

from __future__ import annotations

from .models import Box, Detection, Spot, Telemetry
from .settings import Settings, turned

SHAPE = 9 / 16  # the height of a picture, as a part of its width

# How long something is in metres, from above. A drain cover is never a car.
LENGTHS = {"person": (0.45, 2.5), "vehicle": (2.5, 25)}


class GroundView:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.camera = settings.camera

    def spot(self, box: Box, reading: Telemetry) -> Spot:
        """Where the middle of a box is on the property map."""
        turn = (reading.heading or 0) + self.camera.compass_error - self.settings.map_up
        dx, dy = turned(*self.from_drone(box, reading), turn)
        x, y = self.settings.on_map(reading.lat, reading.lon)
        return x + dx, y + dy

    def from_drone(self, box: Box, reading: Telemetry) -> tuple[float, float]:
        """Metres from the spot below the drone: to the right and up in the picture."""
        left, top, right, bottom = box
        across = self.camera.view * reading.altitude_m  # metres of ground in the picture
        return (
            ((left + right) / 2 - 0.5) * across,
            (0.5 - (top + bottom) / 2) * across * SHAPE,
        )

    def length(self, box: Box, reading: Telemetry) -> float:
        """The longer side of a box, in metres."""
        left, top, right, bottom = box
        return self.camera.view * reading.altitude_m * max(right - left, (bottom - top) * SHAPE)

    def believable(self, seen: Detection, reading: Telemetry) -> bool:
        """Is it the right size, on the property, and not something we know to be a lookalike?"""
        shortest, longest = LENGTHS[seen.kind]
        if not shortest <= self.length(seen.box, reading) <= longest:
            return False
        spot = self.spot(seen.box, reading)
        if any(apart(spot, place) < 2 for place in self.camera.lookalikes[seen.kind]):
            return False
        return self.settings.zone_at(*spot) is not None


def apart(a: Spot, b: Spot) -> float:
    """Metres between two spots."""
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
