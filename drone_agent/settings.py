"""Reads the property settings file: zones, alert limits and memory limits."""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAPLE_YARD = ROOT / "config" / "maple_yard.toml"
METRES_PER_DEGREE = 111_320


@dataclass(frozen=True)
class Zone:
    """A named rectangle on the property, in metres from the dock."""

    name: str
    east: tuple[float, float]
    north: tuple[float, float]
    words: tuple[str, ...] = ()
    entrance: bool = False
    restricted: bool = False

    def contains(self, east: float, north: float) -> bool:
        return self.east[0] <= east <= self.east[1] and self.north[0] <= north <= self.north[1]


@dataclass(frozen=True)
class Settings:
    property_name: str
    dock: tuple[float, float]
    east: tuple[float, float]
    north: tuple[float, float]
    max_altitude_m: float
    min_battery_pct: float
    zones: tuple[Zone, ...]

    night_start: time
    night_end: time
    loiter: timedelta
    loiter_max_gap: timedelta
    after_hours_zones: tuple[str, ...]
    repeat_visits_per_day: int
    incident_gap: timedelta
    authorised: tuple[str, ...]

    person_memory: timedelta
    revisit_gap: timedelta
    relog_after: timedelta
    telemetry_max_age: timedelta

    @classmethod
    def load(cls, path: Path | str = MAPLE_YARD) -> Settings:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        site, alerts, memory = raw["property"], raw["alerts"], raw["memory"]
        zones = tuple(
            Zone(
                name=z["name"],
                east=tuple(z["east"]),
                north=tuple(z["north"]),
                words=tuple(z.get("words", ())),
                entrance=z.get("entrance", False),
                restricted=z.get("restricted", False),
            )
            for z in raw["zones"]
        )
        return cls(
            property_name=site["name"],
            dock=(site["dock_lat"], site["dock_lon"]),
            east=tuple(site["east"]),
            north=tuple(site["north"]),
            max_altitude_m=site["max_altitude_m"],
            min_battery_pct=site["min_battery_pct"],
            zones=zones,
            night_start=time.fromisoformat(alerts["night_start"]),
            night_end=time.fromisoformat(alerts["night_end"]),
            loiter=timedelta(seconds=alerts["loiter_seconds"]),
            loiter_max_gap=timedelta(seconds=alerts["loiter_max_gap_seconds"]),
            after_hours_zones=tuple(alerts["after_hours_zones"]),
            repeat_visits_per_day=alerts["repeat_visits_per_day"],
            incident_gap=timedelta(minutes=alerts["incident_gap_minutes"]),
            authorised=tuple(alerts["authorised"]),
            person_memory=timedelta(minutes=memory["person_minutes"]),
            revisit_gap=timedelta(minutes=memory["revisit_minutes"]),
            relog_after=timedelta(minutes=memory["relog_minutes"]),
            telemetry_max_age=timedelta(seconds=memory["telemetry_max_age_seconds"]),
        )

    def metres_from_dock(self, lat: float, lon: float) -> tuple[float, float]:
        """GPS position as (metres east, metres north) of the dock."""
        dock_lat, dock_lon = self.dock
        east = (lon - dock_lon) * METRES_PER_DEGREE * math.cos(math.radians(dock_lat))
        north = (lat - dock_lat) * METRES_PER_DEGREE
        return east, north

    def gps(self, east: float, north: float) -> tuple[float, float]:
        """The opposite of metres_from_dock."""
        dock_lat, dock_lon = self.dock
        lat = dock_lat + north / METRES_PER_DEGREE
        lon = dock_lon + east / (METRES_PER_DEGREE * math.cos(math.radians(dock_lat)))
        return lat, lon

    def zone_at(self, lat: float, lon: float) -> str | None:
        east, north = self.metres_from_dock(lat, lon)
        return next((z.name for z in self.zones if z.contains(east, north)), None)

    def in_flying_area(self, lat: float, lon: float) -> bool:
        east, north = self.metres_from_dock(lat, lon)
        return self.east[0] <= east <= self.east[1] and self.north[0] <= north <= self.north[1]

    def is_night(self, moment: datetime) -> bool:
        now = moment.time()
        if self.night_start <= self.night_end:
            return self.night_start <= now < self.night_end
        return now >= self.night_start or now < self.night_end

    def zone(self, name: str) -> Zone | None:
        return next((z for z in self.zones if z.name == name), None)
