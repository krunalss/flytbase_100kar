"""Finding frames and events again by time, place, object or word."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import Watch, at


@pytest.fixture(scope="module")
def store():
    return (
        Watch()
        .see(
            "09:10:00 main gate | Blue Ford F150 entering",
            "09:12:00 garage | Blue Ford F150 parked, worker in yellow vest loading tools",
            "09:14:00 parking lot | Red truck and silver sedan parked",
            "09:16:00 back fence | Back fence intact, nobody around",
        )
        .store
    )


def ids(frames):
    return [frame["id"] for frame in frames]


def test_frames_by_time(store):
    assert ids(store.frames(start=at("09:11:00"), end=at("09:14:00"))) == [2, 3]


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"object": "truck"}, [1, 2, 3]),
        ({"object": "truck", "colour": "blue"}, [1, 2]),
        ({"object": "ford f150"}, [1, 2]),
        ({"object": "vehicle"}, [1, 2, 3]),
        ({"object": "person"}, [2]),
        ({"object": "yellow vest"}, [2]),
        ({"object": "bus"}, []),
        ({"zone": "garage"}, [2]),
        ({"zone": "garage", "object": "truck"}, [2]),
        ({"words": "loading tools"}, [2]),
        ({"words": 'fence "intact'}, [4]),
    ],
)
def test_frames_by_object_place_and_word(store, filters, expected):
    assert ids(store.frames(**filters)) == expected


def test_all_truck_events(store):
    assert [event["text"] for event in store.events(object="truck")] == [
        "Blue Ford F150 entered through main gate, 09:10.",
        "Blue Ford F150 spotted at garage, 09:12.",
        "Red truck spotted at parking lot, 09:14.",
    ]


def test_frames_list_the_objects_in_them(store):
    (frame,) = store.frames(zone="parking lot")
    assert [item["label"] for item in frame["objects"]] == ["Red truck", "Silver sedan"]


def test_many_visitors_can_read_at_the_same_time(patrol_store):
    with ThreadPoolExecutor(16) as visitors:
        counts = list(visitors.map(lambda _: len(patrol_store.frames()), range(64)))
    assert counts == [44] * 64
