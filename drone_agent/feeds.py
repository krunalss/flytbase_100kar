"""Reads the recorded feeds and plays them back as one stream."""

from __future__ import annotations

import csv
import heapq
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path

from .models import Detection, Frame, Telemetry


def read_frames(path: Path | str) -> list[Frame]:
    """One row per frame, with its number, time and description. Real footage also has images."""
    return [
        Frame(
            id=int(row["frame"]),
            time=datetime.fromisoformat(row["time"]),
            description=row["description"],
            image=row.get("image") or None,
            described_by=row.get("described_by") or None,
        )
        for row in _rows(path)
    ]


def add_detections(frames: list[Frame], path: Path | str) -> None:
    """Real footage: give each frame what the detector and the tracker found in it."""
    found = {frame.id: [] for frame in frames}
    for row in _rows(path):
        found[int(row["frame"])].append(
            Detection(
                kind="person" if row["type"] == "person" else "vehicle",
                type=row["type"],
                name=row["name"],
                colour=row["colour"] or None,
                clothing=row["clothing"] or None,
                activity=row["activity"],
                track=int(row["track"]),
                confidence=float(row["confidence"]),
                box=tuple(float(row[side]) for side in ("left", "top", "right", "bottom")),
                spot=(float(row["x"]), float(row["y"])),
            )
        )
    for frame in frames:
        frame.detections = found[frame.id]


def read_telemetry(path: Path | str) -> list[Telemetry]:
    return [
        Telemetry(
            time=datetime.fromisoformat(row["time"]),
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            altitude_m=float(row["altitude_m"]),
            battery_pct=float(row["battery_pct"]) if row.get("battery_pct") else None,
            heading=float(row["heading"]) if row.get("heading") else None,
        )
        for row in _rows(path)
    ]


def merge(telemetry: Iterable[Telemetry], frames: Iterable[Frame]) -> Iterator[Telemetry | Frame]:
    """Both feeds in time order. At the same second, telemetry comes first."""
    return heapq.merge(telemetry, frames, key=lambda item: (item.time, isinstance(item, Frame)))


def _rows(path: Path | str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))
