"""Reads the property settings file: zones, alert limits and memory limits."""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAPLE_YARD = ROOT / "config" / "maple_yard.toml"
CAR_PARK = ROOT / "config" / "car_park.toml"
METRES_PER_DEGREE = 111_320


@dataclass(frozen=True)
class Zone:
    """A named rectangle on the property map, in metres from the dock."""

    name: str
    x: tuple[float, float]
    y: tuple[float, float]
    words: tuple[str, ...] = ()
    entrance: bool = False
    restricted: bool = False
    public: bool = False
    max_stay: timedelta | None = None  # for someone on foot, by day

    def contains(self, x: float, y: float, margin: float = 0) -> bool:
        return (
            self.x[0] - margin <= x <= self.x[1] + margin
            and self.y[0] - margin <= y <= self.y[1] + margin
        )


@dataclass(frozen=True)
class Camera:
    """A camera that looks straight down."""

    view: float  # metres of ground across the picture, for each metre of height
    compass_error: float  # degrees to add to what the drone's compass says
    lookalikes: dict[str, list]  # spots where something else looks like a person or vehicle


@dataclass(frozen=True)
class Settings:
    property_name: str
    dock: tuple[float, float]
    map_up: float
    x: tuple[float, float]
    y: tuple[float, float]
    max_altitude_m: float
    min_battery_pct: float
    zones: tuple[Zone, ...]
    camera: Camera | None

    night_start: time
    night_end: time
    loiter: timedelta
    loiter_max_gap: timedelta
    after_hours_zones: tuple[str, ...]
    repeat_visits_per_day: int
    incident_gap: timedelta
    authorised: tuple[str, ...]
    clear_of_people_m: float

    person_memory: timedelta
    revisit_gap: timedelta
    relog_after: timedelta
    telemetry_max_age: timedelta

    @classmethod
    def load(cls, path: Path | str = MAPLE_YARD) -> Settings:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        site, alerts, memory, camera = raw["property"], raw["alerts"], raw["memory"], None
        if "camera" in raw:
            camera = Camera(**raw["camera"])
        return cls(
            property_name=site["name"],
            dock=(site["dock_lat"], site["dock_lon"]),
            map_up=site.get("map_up", 0),
            x=tuple(site["x"]),
            y=tuple(site["y"]),
            max_altitude_m=site["max_altitude_m"],
            min_battery_pct=site["min_battery_pct"],
            zones=tuple(_zone(zone) for zone in raw["zones"]),
            camera=camera,
            night_start=time.fromisoformat(alerts["night_start"]),
            night_end=time.fromisoformat(alerts["night_end"]),
            loiter=timedelta(seconds=alerts["loiter_seconds"]),
            loiter_max_gap=timedelta(seconds=alerts["loiter_max_gap_seconds"]),
            after_hours_zones=tuple(alerts["after_hours_zones"]),
            repeat_visits_per_day=alerts["repeat_visits_per_day"],
            incident_gap=timedelta(minutes=alerts["incident_gap_minutes"]),
            authorised=tuple(alerts["authorised"]),
            clear_of_people_m=alerts.get("clear_of_people_m", 0),
            person_memory=timedelta(minutes=memory["person_minutes"]),
            revisit_gap=timedelta(minutes=memory["revisit_minutes"]),
            relog_after=timedelta(minutes=memory["relog_minutes"]),
            telemetry_max_age=timedelta(seconds=memory["telemetry_max_age_seconds"]),
        )

    def on_map(self, lat: float, lon: float) -> tuple[float, float]:
        """A GPS position as metres to the right and up from the dock."""
        dock_lat, dock_lon = self.dock
        east = (lon - dock_lon) * METRES_PER_DEGREE * math.cos(math.radians(dock_lat))
        north = (lat - dock_lat) * METRES_PER_DEGREE
        return turned(east, north, -self.map_up)

    def gps(self, x: float, y: float) -> tuple[float, float]:
        """The opposite of on_map."""
        dock_lat, dock_lon = self.dock
        east, north = turned(x, y, self.map_up)
        lat = dock_lat + north / METRES_PER_DEGREE
        lon = dock_lon + east / (METRES_PER_DEGREE * math.cos(math.radians(dock_lat)))
        return lat, lon

    def zone_at(self, x: float, y: float) -> str | None:
        return next((zone.name for zone in self.zones if zone.contains(x, y)), None)

    def in_flying_area(self, x: float, y: float) -> bool:
        return self.x[0] <= x <= self.x[1] and self.y[0] <= y <= self.y[1]

    def is_night(self, moment: datetime) -> bool:
        now = moment.time()
        if self.night_start <= self.night_end:
            return self.night_start <= now < self.night_end
        return now >= self.night_start or now < self.night_end

    def zone(self, name: str) -> Zone | None:
        return next((z for z in self.zones if z.name == name), None)


def turned(x: float, y: float, degrees: float) -> tuple[float, float]:
    """A step of x to the right and y up, after a turn to the right (clockwise)."""
    sin, cos = math.sin(math.radians(degrees)), math.cos(math.radians(degrees))
    return x * cos + y * sin, y * cos - x * sin


def _zone(raw: dict) -> Zone:
    max_stay = raw.get("max_stay_seconds")
    return Zone(
        name=raw["name"],
        x=tuple(raw["x"]),
        y=tuple(raw["y"]),
        words=tuple(raw.get("words", ())),
        entrance=raw.get("entrance", False),
        restricted=raw.get("restricted", False),
        public=raw.get("public", False),
        max_stay=timedelta(seconds=max_stay) if max_stay else None,
    )
