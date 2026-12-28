"""From a box in the picture to a spot on the map."""

from datetime import datetime

import pytest

from drone_agent.camera import GroundView
from drone_agent.models import Detection, Telemetry
from drone_agent.settings import CAR_PARK, Settings

SETTINGS = Settings.load(CAR_PARK)
GROUND = GroundView(SETTINGS)
ACROSS = 1.19 * 20  # metres of ground across a picture taken from 20 m


def above(x: float, y: float, heading: float = 64) -> Telemetry:
    """The drone at 20 m above a spot. At a heading of 64 the picture is not turned on the map."""
    lat, lon = SETTINGS.gps(x, y)
    return Telemetry(datetime(2019, 8, 29, 9, 19), lat, lon, altitude_m=20, heading=heading)


def thing(kind: str, x: float, y: float, size: float) -> Detection:
    """A box of `size` metres, `x` metres to the right of the middle and `y` metres up."""
    half, middle, down = size / 2 / ACROSS, 0.5 + x / ACROSS, 0.5 - y / ACROSS * 16 / 9
    box = (middle - half, down - half * 16 / 9, middle + half, down + half * 16 / 9)
    return Detection(kind, kind, kind, box=box)


@pytest.mark.parametrize("heading", [0, 64, 200])
def test_the_middle_of_the_picture_is_the_spot_below_the_drone(heading):
    seen = thing("person", 0, 0, 1)
    assert GROUND.spot(seen.box, above(3, 8, heading)) == pytest.approx((3, 8), abs=0.01)


def test_right_in_the_picture_is_right_on_the_map():
    assert GROUND.spot(thing("person", 4, 2, 1).box, above(3, 8)) == pytest.approx(
        (7, 10), abs=0.01
    )


def test_when_the_drone_turns_the_picture_turns_with_it():
    looking_right = above(3, 8, heading=64 + 90)  # up in the picture is now right on the map
    spot = GROUND.spot(thing("person", 0, 5, 1).box, looking_right)
    assert spot == pytest.approx((8, 8), abs=0.01)


def test_sizes_are_in_metres():
    assert GROUND.length(thing("vehicle", 0, 0, 4.5).box, above(3, 8)) == pytest.approx(4.5)


def test_a_drain_cover_is_not_a_car():
    assert GROUND.believable(thing("vehicle", 0, 0, 4.5), above(3, 8))
    assert not GROUND.believable(thing("vehicle", 0, 0, 0.6), above(3, 8))


def test_the_lamp_posts_are_not_people():
    assert GROUND.believable(thing("person", 0, 0, 0.8), above(3, 8))
    assert not GROUND.believable(thing("person", 0, 0, 0.8), above(-1.2, 12))


def test_what_lies_outside_the_property_is_left_out():
    assert not GROUND.believable(thing("person", 0, 0, 0.8), above(14, 5))
