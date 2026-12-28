"""Everything the dashboard shows about one patrol, as plain data for the web page."""

from __future__ import annotations

from .ai import Groq
from .changes import compare, whole_day
from .explain import explain
from .patrols import Patrol
from .settings import Settings
from .store import Store
from .summary import summarise


def take_snapshot(patrol: Patrol, store: Store, ai: Groq | None = None) -> dict:
    settings = patrol.settings
    days = store.days()
    frames = store.frames()
    summaries = {"all": summarise(store, settings.property_name, ai)}
    summaries |= {
        day.isoformat(): summarise(store, settings.property_name, ai, **whole_day(day))
        for day in days
    }
    return {
        "title": patrol.title,
        "about": patrol.about,
        "property": settings.property_name,
        "area": {"x": settings.x, "y": settings.y},
        "view": settings.camera.view if settings.camera else 1.8,
        "map": patrol.map,
        "night": [f"{settings.night_start:%H:%M}", f"{settings.night_end:%H:%M}"],
        "zones": [
            {
                "name": zone.name,
                "x": zone.x,
                "y": zone.y,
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
        "frames": [on_map(frame, settings) | {"steps": explain(store, frame)} for frame in frames],
        "path": [on_map(reading, settings) for reading in store.telemetry()],
        "cards": store.cards(),
        "events": store.events(),
        "alerts": [alert | {"frame_id": _frame_to_show(alert, frames)} for alert in store.alerts()],
        "questions": patrol.questions,
        "tries": patrol.tries,
    }


def _frame_to_show(alert: dict, frames: list[dict]) -> int:
    """The frame that raised the alert. A drone alert has none, so the first frame after it."""
    if alert["frames"]:
        return alert["frames"][0]
    later = [frame["id"] for frame in frames if frame["time"] >= alert["time"]]
    return later[0] if later else frames[-1]["id"]


def on_map(row: dict, settings: Settings) -> dict:
    """Swap the GPS position for metres from the dock, which the page can draw directly."""
    lat, lon = row.pop("lat"), row.pop("lon")
    if lat is not None:
        x, y = settings.on_map(lat, lon)
        row |= {"x": round(x, 1), "y": round(y, 1)}
    if row["heading"] is not None and settings.camera:  # how far the picture is turned on the map
        row["turn"] = round(row["heading"] + settings.camera.compass_error - settings.map_up, 1)
    return row
