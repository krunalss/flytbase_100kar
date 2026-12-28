"""What the agent logs, what it remembers and when it raises an alert."""

from helpers import Watch, next_day

MIDNIGHT_VISITOR = (
    "00:00:00 main gate | Person in dark hoodie standing at the main gate",
    "00:00:20 main gate | Person in dark hoodie standing at the main gate",
    "00:00:40 main gate | Person in dark hoodie standing at the main gate",
    "00:01:00 main gate | Person in dark hoodie standing at the main gate",
)

# --- the log ------------------------------------------------------------------


def test_truck_is_logged_with_place_and_time():
    watch = Watch().see("12:00:00 garage | Blue Ford F150 parked")
    assert watch.log == ["Blue Ford F150 spotted at garage, 12:00."]


def test_parked_truck_is_logged_once_not_in_every_frame():
    watch = Watch().see(*(f"12:00:{s} garage | Blue Ford F150 parked" for s in ("00", "20", "40")))
    assert len(watch.log) == 1
    assert len(watch.store.frames(object="truck")) == 3  # but every frame is in the index


def test_empty_frame_is_indexed_without_a_log_line():
    watch = Watch().see("08:00:00 main gate | Main gate closed, nobody around")
    assert watch.log == []
    assert len(watch.store.frames()) == 1


# --- property memory ----------------------------------------------------------


def test_same_truck_entering_twice_is_one_truck_with_two_visits():
    watch = Watch().see(
        "09:10:00 main gate | Blue Ford F150 entering",
        "10:30:00 main gate | Blue Ford F150 leaving",
        "11:58:00 main gate | Blue Ford F150 entering",
    )
    (truck,) = watch.store.cards(object="truck")
    assert [visit["entered_at"][11:16] for visit in truck["visits"]] == ["09:10", "11:58"]


def test_entry_seen_in_two_frames_is_one_visit():
    watch = Watch().see(
        "09:10:00 main gate | Red car entering", "09:10:20 main gate | Red car entering"
    )
    assert watch.log == ["Red car entered through main gate, 09:10."]


def test_waiting_at_the_gate_is_not_an_entry_yet():
    watch = Watch().see(
        "09:10:00 main gate | Blue truck waiting", "09:10:30 main gate | Blue truck entering"
    )
    assert watch.log == [
        "Blue truck spotted at main gate, 09:10.",
        "Blue truck entered through main gate, 09:10.",
    ]


def test_different_colour_or_type_is_a_different_vehicle():
    watch = Watch().see(
        "09:00:00 garage | Blue truck parked",
        "09:01:00 garage | Red truck parked",
        "09:02:00 garage | Blue van parked",
    )
    assert len(watch.store.cards()) == 3


def test_two_people_in_one_frame_are_two_people():
    watch = Watch().see("12:00:00 parking lot | Two people walking")
    assert len(watch.store.cards(object="person")) == 2


def test_closer_look_adds_details_to_the_same_card():
    watch = Watch().see(
        "09:10:00 main gate | Blue truck entering", "09:12:00 garage | Blue Ford F150 parked"
    )
    assert [card["label"] for card in watch.store.cards()] == ["Blue Ford F150"]


def test_vehicles_are_remembered_the_next_day_but_people_are_not():
    seen = "12:00:00 garage | White van parked, person in red jacket standing"
    watch = Watch().see(seen).see(seen, day=next_day())
    assert len(watch.store.cards(object="van")) == 1
    assert len(watch.store.cards(object="person")) == 2


def test_memory_survives_a_restart():
    first = Watch().see("09:10:00 main gate | Blue Ford F150 entering")
    second = Watch(first.store).see(
        "10:30:00 main gate | Blue Ford F150 leaving",
        "11:58:00 main gate | Blue Ford F150 entering",
    )
    (truck,) = second.store.cards(object="truck")
    assert len(truck["visits"]) == 2


# --- night loitering ----------------------------------------------------------


def test_person_at_the_gate_at_midnight_raises_an_alert():
    watch = Watch().see(*MIDNIGHT_VISITOR)
    assert watch.alert_texts == ["Person loitering at main gate, 00:01."]


def test_alert_explains_itself_and_says_what_to_do():
    (alert,) = Watch().see(*MIDNIGHT_VISITOR).alerts
    assert alert.severity == "high"
    assert "Person in dark hoodie stayed at the main gate for 60 seconds" in alert.reason
    assert "send a guard to the main gate" in alert.recommendation


def test_one_visitor_is_one_alert_that_keeps_growing():
    watch = Watch().see(*MIDNIGHT_VISITOR, "00:01:30 main gate | Person in dark hoodie standing")
    (alert,) = watch.store.alerts()
    assert alert["frames"] == [4, 5]
    assert alert["last_time"].endswith("00:01:30")


def test_no_alert_for_the_same_scene_at_noon():
    watch = Watch().see(*(line.replace("00:0", "12:0", 1) for line in MIDNIGHT_VISITOR))
    assert watch.alerts == []


def test_no_alert_before_a_full_minute():
    assert Watch().see(*MIDNIGHT_VISITOR[:3]).alerts == []


def test_two_glimpses_far_apart_are_not_loitering():
    watch = Watch().see(MIDNIGHT_VISITOR[0], "00:04:00 main gate | Person in dark hoodie walking")
    assert watch.alerts == []


def test_guard_on_duty_is_not_an_intruder():
    watch = Watch().see(
        *(line.replace("Person in dark hoodie", "Security guard") for line in MIDNIGHT_VISITOR),
        "00:03:00 back fence | Security guard walking",
    )
    assert watch.alerts == []


def test_stranger_is_never_mistaken_for_the_guard():
    watch = Watch().see(
        "23:00:00 back fence | Security guard walking", "23:00:20 back fence | Person climbing"
    )
    assert watch.alert_texts == ["Person climbing back fence, 23:00."]


# --- the other security rules -------------------------------------------------


def test_fence_climber_alert_remembers_the_loitering():
    watch = Watch().see(*MIDNIGHT_VISITOR, "00:03:00 back fence | Person in dark hoodie climbing")
    breach = watch.alerts[-1]
    assert breach.text == "Person climbing back fence, 00:03."
    assert "Person loitering at main gate, 00:01." in breach.context


def test_fence_is_off_limits_by_day_too():
    watch = Watch().see("12:00:00 back fence | Person walking")
    assert watch.alert_texts == ["Person at back fence, 12:00."]


def test_vehicle_at_the_garage_at_night_raises_an_alert():
    watch = Watch().see("22:45:00 garage | Grey van parked")
    assert watch.alert_texts == ["Grey van at garage after hours, 22:45."]
    assert "never been seen here before" in watch.alerts[0].context


def test_vehicle_in_the_parking_lot_at_night_is_fine():
    assert Watch().see("22:45:00 parking lot | Silver sedan parked").alerts == []


def test_third_entry_in_a_day_is_flagged_once():
    watch = Watch()
    for hour in (18, 19, 20, 21):
        watch.see(f"{hour}:00:00 main gate | Red hatchback entering")
        watch.see(f"{hour}:02:00 main gate | Red hatchback leaving")
    assert watch.alert_texts == ["Red hatchback entered 3 times today, 20:00."]
    assert "18:00, 19:00 and 20:00" in watch.alerts[0].context


def test_entries_on_different_days_do_not_add_up():
    watch = Watch()
    day = next_day()
    watch.see(
        "18:00:00 main gate | Red hatchback entering", "18:02:00 main gate | Red hatchback leaving"
    )
    for hour in (18, 19):
        watch.see(f"{hour}:00:00 main gate | Red hatchback entering", day=day)
        watch.see(f"{hour}:02:00 main gate | Red hatchback leaving", day=day)
    assert watch.alerts == []
