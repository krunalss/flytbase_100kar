"""The real footage from start to end: three minutes above an office car park."""

import csv

import pytest
from PIL import Image

from drone_agent.patrols import PATROLS
from drone_agent.store import Store

PATROL = PATROLS["real"]


@pytest.fixture(scope="module")
def store():
    store = Store()
    for _ in PATROL.watch(store):
        pass
    return store


def labels(rows: list[dict]) -> list[str]:
    return [row["label"] for row in rows]


def test_every_frame_has_its_picture_and_its_telemetry(store):
    frames = store.frames()
    assert len(frames) == 162
    assert all((PATROL.folder / "frames" / frame["image"]).exists() for frame in frames)
    assert all(frame["altitude_m"] > 10 for frame in frames)


def test_the_map_covers_the_flying_area():
    settings = PATROL.settings
    width, height = Image.open(PATROL.folder / PATROL.map).size
    metres = (settings.x[1] - settings.x[0], settings.y[1] - settings.y[0])
    assert width / height == pytest.approx(metres[0] / metres[1], abs=0.01)


def test_six_cars_are_parked_and_five_vehicles_pass_by(store):
    parked = store.objects(zone="car park", object="vehicle")
    assert labels(parked) == [
        "Grey estate car",
        "White hatchback",
        "Grey estate car",
        "White hatchback",
        "Silver hatchback",
        "Black hatchback",
    ]
    passed = store.events(kind="passed")
    assert [event["text"] for event in passed] == [
        "Blue lorry passed by on the road, 09:18.",
        "Silver estate car passed by on the road, 09:18.",
        "Silver hatchback passed by on the road, 09:19.",
        "White hatchback passed by on the road, 09:19.",
        "White hatchback passed by on the road, 09:20.",
    ]


def test_the_person_is_one_person_although_the_drone_lost_them_twice(store):
    (person,) = store.cards(object="person")
    assert person["label"] == "Person in white shirt"
    assert person["zones"] == ["driveway", "car park"]
    with open(PATROL.folder / "detections.csv", newline="", encoding="utf-8") as file:
        tracks = {row["track"] for row in csv.DictReader(file) if row["type"] == "person"}
    assert len(tracks) == 3


def test_the_alerts(store):
    loitering, drone = sorted(store.alerts(), key=lambda alert: alert["rule"] != "loitering")
    assert loitering["text"] == "Person loitering at car park, 09:21."
    assert "by day" in loitering["reason"].lower()
    assert "at the driveway" in loitering["context"]
    assert drone["text"] == "Drone almost above a person, 09:19."
    assert "5 m clear of people" in drone["reason"]


def test_truck_events(store):
    assert labels(store.events(object="truck")) == ["Blue lorry"]
