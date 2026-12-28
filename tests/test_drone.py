"""Telemetry: pairing frames with a place, and keeping the drone itself safe."""

from helpers import SETTINGS, Watch, at

from drone_agent.models import Frame


def test_gps_tells_us_the_zone_when_the_frame_does_not():
    watch = Watch().fly("12:00:00", east=60, north=0)
    result = watch.agent.on_frame(Frame(1, at("12:00:05"), "Blue Ford F150 parked"))
    assert result.events[0].text == "Blue Ford F150 spotted at garage, 12:00."


def test_place_named_in_the_frame_beats_the_drone_position():
    watch = Watch().fly("12:00:00", east=60, north=0)
    result = watch.agent.on_frame(Frame(1, at("12:00:05"), "Blue truck at the main gate"))
    assert result.events[0].zone == "main gate"


def test_old_telemetry_is_not_trusted():
    watch = Watch().fly("12:00:00", east=60, north=0)
    result = watch.agent.on_frame(Frame(1, at("12:01:00"), "Blue truck parked"))
    assert result.events[0].text == "Blue truck spotted at unknown zone, 12:01."


def test_frame_is_stored_with_position_altitude_and_battery():
    watch = Watch().fly("12:00:00", east=60, north=0, altitude=31, battery=77)
    watch.agent.on_frame(Frame(1, at("12:00:00"), "Garage doors shut"))
    (frame,) = watch.store.frames()
    assert (frame["zone"], frame["altitude_m"], frame["battery_pct"]) == ("garage", 31, 77)


def test_gps_and_metres_convert_both_ways():
    east, north = SETTINGS.metres_from_dock(*SETTINGS.gps(60, -62))
    assert round(east, 6) == 60 and round(north, 6) == -62


def test_low_battery_is_reported_once():
    watch = (
        Watch()
        .fly("10:00:00", battery=21)
        .fly("10:00:05", battery=19.9)
        .fly("10:00:10", battery=19)
    )
    assert watch.alert_texts == ["Drone battery at 19%, 10:00."]


def test_low_battery_during_an_incident_asks_for_a_guard_to_take_over():
    watch = Watch().see("22:45:00 garage | Grey van parked").fly("22:46:00", east=60, battery=19)
    alert = watch.alerts[-1]
    assert "Grey van at garage after hours" in alert.context
    assert "Send a guard to the garage" in alert.recommendation


def test_flying_too_high_or_too_far_raises_an_alert():
    watch = Watch().fly("10:00:00", altitude=64).fly("10:00:05", east=140)
    assert watch.alert_texts == [
        "Drone at 64 m altitude, 10:00.",
        "Drone outside its flying area, 10:00.",
    ]
