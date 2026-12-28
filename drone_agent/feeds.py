"""Reads the two recorded feeds and plays them back as one stream."""

from __future__ import annotations

import csv
import heapq
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path

from .models import Frame, Telemetry


def read_frames(path: Path | str) -> list[Frame]:
    """Text frames: one row per frame with its number, time and description."""
    return [
        Frame(int(row["frame"]), datetime.fromisoformat(row["time"]), row["description"])
        for row in _rows(path)
    ]


def read_telemetry(path: Path | str) -> list[Telemetry]:
    return [
        Telemetry(
            time=datetime.fromisoformat(row["time"]),
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            altitude_m=float(row["altitude_m"]),
            battery_pct=float(row["battery_pct"]) if row.get("battery_pct") else None,
        )
        for row in _rows(path)
    ]


def merge(telemetry: Iterable[Telemetry], frames: Iterable[Frame]) -> Iterator[Telemetry | Frame]:
    """Both feeds in time order. At the same second, telemetry comes first."""
    return heapq.merge(telemetry, frames, key=lambda item: (item.time, isinstance(item, Frame)))


def _rows(path: Path | str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))
