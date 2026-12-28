"""Writes the simulated patrol: two days of drone flights over a made-up property.

    python scripts/make_simulated_patrol.py

It writes data/simulated/frames.csv (one sentence per video frame, standing in for the
picture) and data/simulated/telemetry.csv (a GPS, altitude and battery reading every 5
seconds). There is nothing random in it, so the files always come out the same.
"""

from __future__ import annotations

import csv
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drone_agent.settings import Settings

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "simulated"
READING_EVERY = timedelta(seconds=5)
TAKE_OFF = timedelta(seconds=25)  # from the dock to the first frame
HOVER = timedelta(seconds=6)  # the drone is in place this long before a frame
BATTERY_PER_MINUTE = 3.2  # a full charge lasts about half an hour

# Where the drone hovers for each zone: metres east and north of the dock, and altitude.
HOVER_POINTS = {
    "main gate": (0, -62, 28),
    "parking lot": (-55, -8, 35),
    "garage": (60, -5, 30),
    "back fence": (20, 62, 40),
    "dock": (0, 0, 2),
}

# Each flight: the day, the battery at take-off, and its frames (time, zone, what is seen).
FLIGHTS = [
    ("2026-12-21", 100, [
        ("08:00:00", "main gate", "Main gate closed, no people or vehicles"),
        ("08:01:00", "garage", "Garage doors shut, nobody around"),
        ("08:02:00", "main gate", "White delivery van entering through the main gate"),
        ("08:03:00", "parking lot", "Silver sedan parked in the parking lot"),
        ("08:04:00", "garage", "White delivery van parked at the garage"),
        ("08:06:00", "garage", "Worker in yellow vest unloading boxes from the white delivery van at the garage"),
    ]),
    ("2026-12-21", 100, [
        ("12:00:00", "main gate", "Main gate closed, no activity"),
        ("12:02:00", "parking lot", "Silver sedan parked, two people walking past it"),
        ("12:04:00", "garage", "White delivery van parked at the garage, nobody around"),
    ]),
    ("2026-12-21", 100, [
        ("17:00:00", "main gate", "White delivery van leaving through the main gate"),
        ("17:02:00", "parking lot", "Silver sedan still parked in the parking lot"),
        ("17:04:00", "back fence", "Back fence intact, no people"),
    ]),
    ("2026-12-21", 100, [
        ("22:30:00", "back fence", "Security guard walking along the back fence"),
        ("22:32:00", "main gate", "Main gate closed, no people or vehicles"),
    ]),
    ("2026-12-22", 100, [
        ("00:00:00", "main gate", "Person in dark hoodie standing at the main gate"),
        ("00:00:20", "main gate", "Person in dark hoodie still standing at the main gate"),
        ("00:00:40", "main gate", "Person in dark hoodie looking through the main gate"),
        ("00:01:00", "main gate", "Person in dark hoodie standing at the main gate"),
        ("00:01:20", "main gate", "Person in dark hoodie walking away from the main gate"),
        ("00:03:00", "back fence", "Person in dark hoodie climbing over the back fence"),
        ("00:05:00", "back fence", "Back fence clear, nobody around"),
    ]),
    ("2026-12-22", 100, [
        ("08:00:00", "main gate", "Main gate closed, no activity"),
        ("08:02:00", "parking lot", "Silver sedan parked in the parking lot"),
    ]),
    ("2026-12-22", 100, [
        ("09:10:00", "main gate", "Blue Ford F150 entering through the main gate"),
        ("09:12:00", "garage", "Blue Ford F150 parked at the garage, worker in yellow vest loading tools"),
    ]),
    ("2026-12-22", 100, [
        ("10:30:00", "main gate", "Blue Ford F150 leaving through the main gate"),
    ]),
    ("2026-12-22", 100, [
        ("11:58:00", "main gate", "Blue Ford F150 entering through the main gate"),
        ("12:00:00", "garage", "Blue Ford F150 parked at the garage"),
        ("12:02:00", "parking lot", "Silver sedan parked, two people walking past it"),
    ]),
    ("2026-12-22", 100, [
        ("14:15:00", "main gate", "Blue Ford F150 leaving through the main gate"),
    ]),
    ("2026-12-22", 100, [
        ("18:05:00", "main gate", "Red hatchback entering through the main gate"),
        ("18:06:30", "main gate", "Red hatchback leaving through the main gate"),
    ]),
    ("2026-12-22", 100, [
        ("19:10:00", "main gate", "Red hatchback entering through the main gate"),
        ("19:11:00", "parking lot", "Red hatchback driving slowly past the silver sedan"),
        ("19:12:30", "main gate", "Red hatchback leaving through the main gate"),
    ]),
    ("2026-12-22", 100, [
        ("20:20:00", "main gate", "Red hatchback entering through the main gate"),
        ("20:21:30", "main gate", "Red hatchback leaving through the main gate"),
    ]),
    ("2026-12-22", 80, [
        ("22:28:00", "main gate", "Main gate closed, no people or vehicles"),
        ("22:34:00", "parking lot", "Silver sedan parked with its lights off"),
        ("22:40:00", "back fence", "Back fence intact, nobody around"),
        ("22:45:00", "garage", "Grey van parked at the garage with its lights off"),
        ("22:45:30", "garage", "Two people loading boxes into the grey van at the garage"),
        ("22:46:10", "garage", "Two people closing the doors of the grey van"),
        ("22:48:00", "dock", "Drone landing at the dock, nobody around"),
    ]),
]  # fmt: skip


def main(output: Path = OUTPUT) -> None:
    settings = Settings.load()
    frames, telemetry = [], []
    for day, battery, seen in FLIGHTS:
        seen = [(datetime.fromisoformat(f"{day}T{time}"), zone, text) for time, zone, text in seen]
        frames += [(moment.isoformat(), text) for moment, _, text in seen]
        telemetry += _fly(settings, battery, [(moment, zone) for moment, zone, _ in seen])

    output.mkdir(parents=True, exist_ok=True)
    numbered = [(number, *frame) for number, frame in enumerate(frames, start=1)]
    _write(output / "frames.csv", ("frame", "time", "description"), numbered)
    _write(output / "telemetry.csv", ("time", "lat", "lon", "altitude_m", "battery_pct"), telemetry)


def _fly(settings: Settings, battery: float, stops: list[tuple[datetime, str]]) -> list[tuple]:
    """Readings for one flight: take off, hover at each stop for its frame, and fly on."""
    start = stops[0][0] - TAKE_OFF
    path = [(start, HOVER_POINTS["dock"])]
    for moment, zone in stops:
        path += [(moment - HOVER, HOVER_POINTS[zone]), (moment, HOVER_POINTS[zone])]

    readings, now = [], start
    while now <= stops[-1][0]:
        east, north, altitude = _position_at(path, now)
        flown = (now - start).total_seconds()
        # A light, repeatable sway, so the track does not look ruled with a pencil.
        lat, lon = settings.gps(east + math.sin(flown / 7), north + math.cos(flown / 9))
        level = battery - BATTERY_PER_MINUTE * flown / 60
        readings.append(
            (now.isoformat(), f"{lat:.6f}", f"{lon:.6f}", f"{altitude:.1f}", f"{level:.1f}")
        )
        now += READING_EVERY
    return readings


def _position_at(path: list[tuple], now: datetime) -> tuple[float, ...]:
    """The point on the path at this time, in a straight line between two stops."""
    for (start, a), (end, b) in zip(path, path[1:]):
        if start <= now <= end:
            share = (now - start) / (end - start)
            return tuple(p + (q - p) * share for p, q in zip(a, b))
    return path[-1][1]


def _write(path: Path, header: tuple[str, ...], rows: list[tuple]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    print(f"{len(rows)} rows in {path}")


if __name__ == "__main__":
    main()
