"""Measures how quick the agent is with a long video.

    python scripts/measure_speed.py

Plays the simulated patrol 250 times, each time two days later. That makes 11,000 frames, as many
as a drone films in three hours at one frame a second.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from statistics import median
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drone_agent.agent import SecurityAgent
from drone_agent.changes import whole_day
from drone_agent.feeds import merge, read_frames, read_telemetry
from drone_agent.patrols import PATROLS
from drone_agent.search import FrameSearch, load_embedder
from drone_agent.store import Store

TIMES = 250


def main() -> None:
    patrol, store = PATROLS["simulated"], Store()
    agent = SecurityAgent(patrol.settings, store)
    telemetry = read_telemetry(patrol.folder / "telemetry.csv")
    frames = read_frames(patrol.folder / "frames.csv")
    count = TIMES * len(frames)

    start = perf_counter()
    for number in range(TIMES):
        later, before = timedelta(days=2 * number), number * len(frames)
        readings = [replace(it, time=it.time + later) for it in telemetry]
        pictures = [replace(it, time=it.time + later, id=it.id + before) for it in frames]
        for _ in agent.run(merge(readings, pictures)):
            pass
    print(f"{count} frames, {len(store.cards())} people and vehicles")
    show("Take in one frame", (perf_counter() - start) / count)

    search = FrameSearch(store, load_embedder())
    search.index_new_frames()
    last_day = whole_day(store.days()[-1])
    measure("Truck events on one day", lambda: store.events(object="truck", **last_day))
    measure("Truck events on all days", lambda: store.events(object="truck"))
    measure("Search by meaning", lambda: search.find("someone breaking in"))


def measure(what: str, call: Callable) -> None:
    times = []
    for _ in range(9):
        start = perf_counter()
        call()
        times.append(perf_counter() - start)
    show(what, median(times))


def show(what: str, seconds: float) -> None:
    print(f"{what:<26}{1000 * seconds:6.1f} ms")


if __name__ == "__main__":
    main()
