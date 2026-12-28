"""Memory and alerts on real footage, where each thing has a track and an exact spot on the map."""

from datetime import datetime, timedelta

from drone_agent.agent import SecurityAgent
from drone_agent.models import Detection, Frame, Telemetry
from drone_agent.settings import CAR_PARK, Settings
from drone_agent.store import Store

SETTINGS = Settings.load(CAR_PARK)
MORNING = datetime(2019, 8, 29, 9, 0)
CAR_PARK_SPOT, DRIVEWAY_SPOT = (5, 10), (5, -4)


class Watch:
    """Shows the agent what the detector and the tracker found, one frame at a time."""

    def __init__(self):
        self.store = Store()
        self.agent = SecurityAgent(SETTINGS, self.store)
        self.count = 0

    def see(self, second: float, *found: Detection, drone_at=(-15, 28)) -> list[str]:
        """Returns the texts of the new alerts. The drone is far from everyone, unless told."""
        moment = MORNING + timedelta(seconds=second)
        reading = Telemetry(moment, *SETTINGS.gps(*drone_at), altitude_m=20, heading=64)
        self.agent.on_telemetry(reading)
        self.count += 1
        result = self.agent.on_frame(Frame(self.count, moment, detections=list(found)))
        return [alert.text for alert in result.alerts]

    def labels(self) -> list[str]:
        return [card["label"] for card in self.store.cards()]


def person(track: int, spot: tuple, clothing: str = "white shirt", box=(0.1, 0.1, 0.12, 0.13)):
    looks = {"clothing": clothing, "activity": "standing"}
    return Detection("person", "person", "person", track=track, spot=spot, box=box, **looks)


def car(track: int, spot: tuple, colour: str = "white", activity: str = "parked"):
    looks = {"colour": colour, "activity": activity}
    return Detection("vehicle", "car", "hatchback", track=track, spot=spot, **looks)


def test_two_cars_that_look_the_same_are_two_cars():
    watch = Watch()
    watch.see(0, car(1, (1, 6)), car(2, (1, 14)))
    assert watch.labels() == ["White hatchback", "White hatchback"]


def test_a_new_track_on_the_spot_of_a_known_car_is_that_car():
    watch = Watch()
    watch.see(0, car(1, (1, 6)))
    watch.see(1200, car(7, (1.5, 7)))
    assert watch.labels() == ["White hatchback"]


def test_a_person_is_recognised_by_their_clothes_after_the_track_is_lost():
    watch = Watch()
    watch.see(0, person(1, DRIVEWAY_SPOT))
    watch.see(20, person(2, CAR_PARK_SPOT))
    assert watch.labels() == ["Person in white shirt"]


def test_nobody_can_be_in_two_places_within_a_moment():
    watch = Watch()
    watch.see(0, person(1, (5, -8)))
    watch.see(2, person(2, (5, 20)))
    assert len(watch.labels()) == 2


def test_known_people_are_matched_before_strangers():
    watch = Watch()
    watch.see(0, person(1, (5, 5)))
    watch.see(1, person(2, (5, 6)), person(1, (5, 5)))
    seen = watch.store.frames()[-1]["objects"]
    assert [it["card_id"] for it in seen] == ["P1", "P2"]


def test_a_step_across_the_line_between_two_zones_is_not_a_move():
    watch = Watch()
    watch.see(0, person(1, (5, -1.5)))
    watch.see(1, person(1, (5, -0.5)))
    assert len(watch.store.events()) == 1
    watch.see(2, person(1, (5, 1)))
    assert [event["zone"] for event in watch.store.events()] == ["driveway", "car park"]


def test_a_car_on_the_public_road_only_passes_by():
    watch = Watch()
    watch.see(0, car(1, (-14, 0), activity="driving"))
    assert [event["text"] for event in watch.store.events()] == [
        "White hatchback passed by on the road, 09:00."
    ]
    assert watch.store.cards()[0]["visits"] == []


def test_a_minute_on_foot_in_the_car_park_raises_an_alert_by_day():
    watch = Watch()
    alerts = [watch.see(second, person(1, CAR_PARK_SPOT)) for second in range(0, 61, 10)]
    assert alerts == [[]] * 6 + [["Person loitering at car park, 09:01."]]


def test_the_driveway_has_no_such_limit():
    watch = Watch()
    assert not any(watch.see(second, person(1, DRIVEWAY_SPOT)) for second in range(0, 300, 30))


def test_the_drone_must_stay_clear_of_people():
    below = person(1, CAR_PARK_SPOT, box=(0.5, 0.5, 0.52, 0.53))
    aside = person(1, CAR_PARK_SPOT, box=(0.9, 0.5, 0.92, 0.53))
    assert Watch().see(0, aside) == []
    assert Watch().see(0, below) == ["Drone almost above a person, 09:00."]
