"""Following people and vehicles from picture to picture, with spots in metres on the map."""

from datetime import datetime, timedelta

from drone_agent.models import Detection
from drone_agent.tracker import Tracker

START = datetime(2019, 8, 29, 9, 19)
FRAME = timedelta(seconds=0.2)


def film(tracker: Tracker, *pictures, start: int = 0) -> list[list[int | None]]:
    """Show pictures, each a list of (kind, x, y) or (kind, x, y, confidence). Gives the numbers."""
    numbers = []
    for count, picture in enumerate(pictures, start=start):
        found = [
            Detection(
                kind, kind, kind, confidence=(sure or [0.9])[0], box=(0, 0, 0.1, 0.1), spot=(x, y)
            )
            for kind, x, y, *sure in picture
        ]
        tracker.follow(START + count * FRAME, found)
        numbers.append([seen.track for seen in found])
    return numbers


def test_a_parked_car_and_a_passing_car_keep_their_own_numbers():
    parked = ("vehicle", 1, 5)
    numbers = film(Tracker(), *([parked, ("vehicle", -14, 2.5 * i)] for i in range(10)))
    assert numbers == [[1, 2]] * 10


def test_two_people_who_pass_each_other_are_not_mixed_up():
    numbers = film(
        Tracker(), *([("person", i / 5, 0), ("person", 2 - i / 5, 2)] for i in range(11))
    )
    assert numbers == [[1, 2]] * 11


def test_an_unsure_detection_continues_a_track_but_never_starts_one():
    tracker = Tracker()
    assert film(tracker, [("person", 0, 0, 0.4)]) == [[None]]
    assert film(tracker, [("person", 0, 0, 0.6)], [("person", 0.1, 0, 0.4)], start=1) == [[1], [1]]


def test_a_glimpse_is_not_real():
    tracker = Tracker()
    film(tracker, *([("person", 0, 0)],) * 3)
    assert not tracker.tracks[0].is_real
    film(tracker, *([("person", 0, 0)],) * 3, start=3)
    assert tracker.tracks[0].is_real


def test_what_the_detector_missed_for_a_moment_is_filled_in():
    tracker = Tracker()
    film(tracker, *([("person", spot, 0)] if spot != 4 else [] for spot in range(6)))
    person = tracker.tracks[0]
    person.fill_gaps([START + count * FRAME for count in range(20)])
    assert [seen.spot[0] for _, seen in person.sightings] == [0, 1, 2, 3, 4, 5]


def test_a_long_gap_stays_a_gap():
    tracker = Tracker()
    film(tracker, *([("person", 0, 0)] if count % 10 == 0 else [] for count in range(11)))
    person = tracker.tracks[0]
    person.fill_gaps([START + count * FRAME for count in range(20)])
    assert len(person.sightings) == 2


def test_a_parked_car_is_the_same_car_when_the_drone_comes_back():
    tracker = Tracker()
    film(tracker, *([("vehicle", 1, 5)],) * 10)
    assert film(tracker, [("vehicle", 1.4, 5.5)], start=600) == [[1]]  # two minutes later


def test_a_car_that_drove_off_is_not_the_next_car_on_that_road():
    tracker = Tracker()
    film(tracker, *([("vehicle", -14, 2.5 * i)] for i in range(8)))
    assert film(tracker, [("vehicle", -14, 17.5)], start=50) == [[2]]


def test_parked_cars_correct_the_gps():
    """When all parked cars seem to move by the same step, it was the GPS, not the cars."""
    tracker = Tracker()
    film(tracker, *([("vehicle", 1, 5), ("vehicle", 1, 11), ("person", 6, 0)],) * 10)
    shifted = [
        Detection("vehicle", "car", "car", confidence=0.9, spot=(1.8, 6)),
        Detection("vehicle", "car", "car", confidence=0.9, spot=(1.8, 12)),
        Detection("person", "person", "person", confidence=0.9, spot=(6.8, 1)),
    ]
    tracker.follow(START + 10 * FRAME, shifted)
    person = shifted[-1].spot
    assert (round(person[0], 2), round(person[1], 2)) == (6, 0)


def test_activity_follows_from_the_speed():
    tracker = Tracker()
    film(
        tracker,
        *([("vehicle", 1, 5), ("vehicle", -14, 2.5 * i), ("person", 6, i / 4)] for i in range(10)),
    )
    now = START + 5 * FRAME
    assert [track.activity(now) for track in tracker.tracks] == ["parked", "driving", "walking"]
