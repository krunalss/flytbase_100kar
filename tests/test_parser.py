"""Reading a text frame: which people and vehicles does the sentence mention?"""

import pytest
from helpers import SETTINGS

from drone_agent.parser import parse


def labels(description):
    return [seen.label for seen in parse(description, SETTINGS.zones)]


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Blue Ford F150 entering through the main gate", ["Blue Ford F150"]),
        ("blue truck at gate", ["Blue truck"]),
        ("White delivery van parked at the garage", ["White delivery van"]),
        ("Person in dark hoodie standing at the main gate", ["Person in dark hoodie"]),
        ("A truck and two red cars waiting", ["Truck", "Red car", "Red car"]),
        ("Three people walking", ["Person", "Person", "Person"]),
        ("Two buses parked", ["Bus", "Bus"]),
        ("Truck driver wearing a yellow vest", ["Driver in yellow vest"]),
    ],
)
def test_finds_people_and_vehicles(description, expected):
    assert labels(description) == expected


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Main gate closed, no people or vehicles", []),
        ("Garage doors shut, nobody around", []),
        ("No vehicles, person walking", ["Person"]),
        ("Silver sedan parked, no people", ["Silver sedan"]),
    ],
)
def test_ignores_what_the_frame_says_is_absent(description, expected):
    assert labels(description) == expected


def test_reads_activity_and_place():
    van, worker = parse("White van leaving the garage; worker standing at the gate", SETTINGS.zones)
    assert (van.activity, van.zone) == ("leaving", "garage")
    assert (worker.activity, worker.zone) == ("standing", "main gate")


def test_objects_joined_by_and_share_the_activity():
    assert [seen.activity for seen in parse("A truck and a van parked")] == ["parked", "parked"]


def test_model_tells_us_the_type():
    (seen,) = parse("Blue Ford F150 at the garage")
    assert (seen.type, seen.colour, seen.model) == ("truck", "blue", "Ford F150")


@pytest.mark.parametrize(
    ("sentence", "count"),
    [("12 cars", 12), ("Two dark cars", 2), ("At 10 pm a car", 1), ("12:00 car", 1)],
)
def test_numbers_count_objects_but_times_do_not(sentence, count):
    assert len(parse(sentence)) == count
