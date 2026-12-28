"""Lets a test describe a patrol in a few readable lines."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from drone_agent.agent import SecurityAgent
from drone_agent.models import Alert, Frame, Telemetry
from drone_agent.settings import Settings
from drone_agent.store import Store

SETTINGS = Settings.load()
DAY = date(2026, 12, 22)


class Watch:
    """Shows an agent frames such as `see("00:00:20 main gate | person in dark hoodie")`."""

    def __init__(self, store: Store | None = None):
        self.store = store or Store()
        self.agent = SecurityAgent(SETTINGS, self.store)
        self.alerts: list[Alert] = []
        self.next_frame = 1 + len(self.store.frames())

    def see(self, *lines: str, day: date = DAY) -> Watch:
        for line in lines:
            where, description = line.split(" | ")
            clock, zone_name = where.split(" ", 1)
            zone = SETTINGS.zone(zone_name)
            self.fly(clock, east=sum(zone.east) / 2, north=sum(zone.north) / 2, day=day)
            result = self.agent.on_frame(Frame(self.next_frame, at(clock, day), description))
            self.alerts += result.alerts
            self.next_frame += 1
        return self

    def fly(
        self, clock: str, *, east=0.0, north=0.0, altitude=30.0, battery=90.0, day: date = DAY
    ) -> Watch:
        lat, lon = SETTINGS.gps(east, north)
        reading = Telemetry(at(clock, day), lat, lon, altitude, battery)
        self.alerts += self.agent.on_telemetry(reading).alerts
        return self

    @property
    def log(self) -> list[str]:
        return [event["text"] for event in self.store.events()]

    @property
    def alert_texts(self) -> list[str]:
        return [alert.text for alert in self.alerts]


def at(clock: str, day: date = DAY) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}")


def next_day(day: date = DAY) -> date:
    return day + timedelta(days=1)
