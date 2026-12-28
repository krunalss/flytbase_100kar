"""A visitor can show the agent new frames, and see what it thinks."""

from datetime import time

import pytest
from fastapi.testclient import TestClient

from drone_agent.explain import explain
from drone_agent.patrols import PATROLS
from drone_agent.tryout import NewFrame, try_frames

MIDNIGHT = NewFrame(time(0, 0), "main gate", "Person in red jacket standing at the main gate")
A_MINUTE_LATER = NewFrame(time(0, 1), "main gate", "Person in red jacket still at the main gate")


def show(store, *frames):
    return try_frames(PATROLS["simulated"], store, list(frames))


def test_a_person_who_stays_at_the_gate_at_midnight_raises_an_alert(patrol_store):
    assert show(patrol_store, MIDNIGHT)["alerts"] == []
    result = show(patrol_store, MIDNIGHT, A_MINUTE_LATER)
    assert [alert["text"] for alert in result["alerts"]] == [
        "Person loitering at main gate, 00:01."
    ]


def test_a_truck_is_logged_and_recognised(patrol_store):
    truck = NewFrame(time(12, 0), "garage", "Blue Ford F150 parked at the garage")
    steps = show(patrol_store, truck)["frame"]["steps"]
    assert steps["sees"] == ["Blue Ford F150, parked"]
    assert "last seen at main gate, 22 Dec 14:15" in steps["remembers"][0]
    assert steps["reports"] == ["Blue Ford F150 spotted at garage, 12:00."]


def test_time_only_moves_forward(patrol_store):
    evening = NewFrame(time(23, 59), "garage", "Nobody around")
    result = show(patrol_store, evening, MIDNIGHT)
    assert result["frame"]["time"] == "2026-12-24T00:00:00"


def test_nothing_a_visitor_shows_is_kept(patrol_store):
    before = (len(patrol_store.frames()), len(patrol_store.cards()), len(patrol_store.alerts()))
    show(patrol_store, MIDNIGHT, A_MINUTE_LATER)
    after = (len(patrol_store.frames()), len(patrol_store.cards()), len(patrol_store.alerts()))
    assert after == before


def test_an_empty_frame_has_nothing_to_explain(patrol_store):
    first = patrol_store.frames()[0]
    assert explain(patrol_store, first) == {"sees": [], "remembers": [], "reports": []}


def test_the_page_can_send_frames():
    web = TestClient(pytest.importorskip("app").app)
    frame = {"time": "23:30", "zone": "garage", "text": "Black pickup truck parked"}
    reply = web.post("/api/patrols/simulated/try", json=[frame]).json()
    assert reply["alerts"][0]["text"] == "Black pickup truck at garage after hours, 23:30."
    nowhere = web.post("/api/patrols/simulated/try", json=[frame | {"zone": "the moon"}])
    assert nowhere.status_code == 422
