"""Says in words what the agent did with one frame: what it saw, remembered and reported."""

from __future__ import annotations

from .store import Store
from .wording import clock, day_of


def explain(store: Store, frame: dict) -> dict[str, list[str]]:
    objects = frame["objects"]
    return {
        "sees": [", ".join(filter(None, (it["label"], it["activity"]))) for it in objects],
        "remembers": [_recall(store, it, frame) for it in objects],
        "reports": [event["text"] for event in store.events(frame_id=frame["id"])],
    }


def _recall(store: Store, seen: dict, frame: dict) -> str:
    """What memory knew about a person or vehicle when this frame came in."""
    before = store.sighting_before(seen["card_id"], frame["id"])
    if before is None:
        return f"{seen['label']}: never seen before, so it gets a card"
    how = {
        "track": "followed from frame to frame",
        "no details": "matched by place and time only",
    }.get(seen["matched_on"], f"known by {seen['matched_on']}")
    when = clock(before["time"])
    if day_of(before["time"]) != day_of(frame["time"]):
        when = f"{day_of(before['time'])} {when}"
    return f"{seen['label']}: {how}, last seen at {before['zone']}, {when}"
