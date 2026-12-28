"""Lets a visitor show the agent new frames. It works on a copy, so its real memory is safe."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from .agent import SecurityAgent
from .explain import explain
from .models import Frame, Telemetry
from .patrols import Patrol
from .snapshot import with_metres
from .store import Store


@dataclass
class NewFrame:
    time: time
    zone: str
    text: str


def try_frames(patrol: Patrol, store: Store, frames: list[NewFrame]) -> dict:
    """Play the frames in order, on the day after the patrol. Returns what the last one did."""
    settings, memory = patrol.settings, store.copy()
    agent = SecurityAgent(settings, memory)
    first = memory.frames()[-1]["id"] + 1
    moment = datetime.combine(memory.days()[-1] + timedelta(days=1), time.min)
    for number, new in enumerate(frames, start=first):
        day = moment.date() + timedelta(days=new.time < moment.time())  # time only moves forward
        moment = datetime.combine(day, new.time)
        zone = settings.zone(new.zone)
        lat, lon = settings.gps(sum(zone.east) / 2, sum(zone.north) / 2)
        agent.on_telemetry(Telemetry(moment, lat, lon, altitude_m=30, battery_pct=80))
        agent.on_frame(Frame(number, moment, new.text))
    frame = memory.frames()[-1]
    steps = explain(memory, frame)
    seen = {it["card_id"] for it in frame["objects"]}
    return {
        "frame": with_metres(frame, settings) | {"steps": steps},
        "cards": [card for card in memory.cards() if card["id"] in seen],
        "alerts": [alert for alert in memory.alerts() if frame["id"] in alert["frames"]],
    }
