"""Everything the dashboard shows about one patrol, as plain data for the web page."""

from __future__ import annotations

from .ai import Groq
from .changes import compare, whole_day
from .patrols import Patrol
from .store import Store
from .summary import summarise


def take_snapshot(patrol: Patrol, store: Store, ai: Groq | None = None) -> dict:
    settings = patrol.settings
    days = store.days()
    summaries = {"all": summarise(store, settings.property_name, ai)}
    summaries |= {
        day.isoformat(): summarise(store, settings.property_name, ai, **whole_day(day))
        for day in days
    }
    return {
        "title": patrol.title,
        "about": patrol.about,
        "property": settings.property_name,
        "area": {"east": settings.east, "north": settings.north},
        "night": [f"{settings.night_start:%H:%M}", f"{settings.night_end:%H:%M}"],
        "zones": [
            {
                "name": zone.name,
                "east": zone.east,
                "north": zone.north,
                "entrance": zone.entrance,
                "restricted": zone.restricted,
            }
            for zone in settings.zones
        ],
        "days": [day.isoformat() for day in days],
        "summaries": {name: vars(summary) for name, summary in summaries.items()},
        "changes": {
            day.isoformat(): {
                "before": changes.before.isoformat(),
                "new": [item["id"] for item in changes.new],
                "back": [item["id"] for item in changes.back],
                "still_here": [item["id"] for item in changes.still_here],
                "not_seen": [item["id"] for item in changes.not_seen],
            }
            for day in days
            if (changes := compare(store, day)).before
        },
        "frames": [_with_metres(frame, settings) for frame in store.frames()],
        "path": [_with_metres(reading, settings) for reading in store.telemetry()],
        "cards": store.cards(),
        "events": store.events(),
        "alerts": store.alerts(),
        "questions": patrol.questions,
    }


def _with_metres(row: dict, settings) -> dict:
    """Swap the GPS position for metres from the dock, which the map can draw directly."""
    lat, lon = row.pop("lat"), row.pop("lon")
    if lat is not None:
        east, north = settings.metres_from_dock(lat, lon)
        row |= {"east": round(east, 1), "north": round(north, 1)}
    return row
