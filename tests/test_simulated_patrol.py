"""The whole simulated patrol, start to finish."""

import importlib.util
from datetime import date

from helpers import SETTINGS

from drone_agent.changes import compare
from drone_agent.feeds import read_frames
from drone_agent.settings import ROOT

DATA = ROOT / "data" / "simulated"


def test_the_alerts_are_exactly_these(patrol_store):
    assert [alert["text"] for alert in patrol_store.alerts()] == [
        "Person loitering at main gate, 00:01.",
        "Person climbing back fence, 00:03.",
        "Red hatchback entered 3 times today, 20:20.",
        "Grey van at garage after hours, 22:45.",
        "Drone battery at 19%, 22:46.",
    ]


def test_every_frame_is_indexed_with_a_known_zone(patrol_store):
    frames = patrol_store.frames()
    assert len(frames) == len(read_frames(DATA / "frames.csv"))
    assert all(SETTINGS.zone(frame["zone"]) for frame in frames)


def test_the_drone_was_where_the_frame_says(patrol_store):
    for frame in patrol_store.frames():
        named = {item["zone"] for item in frame["objects"]}
        assert named <= {frame["zone"]}, frame["description"]


def test_the_f150_is_in_the_log_at_noon(patrol_store):
    log = [event["text"] for event in patrol_store.events(object="truck")]
    assert "Blue Ford F150 spotted at garage, 12:00." in log


def test_what_changed_since_the_day_before(patrol_store):
    changes = compare(patrol_store, date(2026, 12, 22))
    assert [car["label"] for car in changes.new] == ["Blue Ford F150", "Red hatchback", "Grey van"]
    assert [car["label"] for car in changes.still_here] == ["Silver sedan"]
    assert [car["label"] for car in changes.not_seen] == ["White delivery van"]
    assert changes.text.endswith("Alerts: 5, up from 0.")


def test_the_first_day_has_nothing_to_compare_with(patrol_store):
    assert "first day on record" in compare(patrol_store, date(2026, 12, 21)).text


def test_the_data_files_match_the_script_that_makes_them(tmp_path):
    path = ROOT / "scripts" / "make_simulated_patrol.py"
    spec = importlib.util.spec_from_file_location("make_simulated_patrol", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    script.main(tmp_path)
    for name in ("frames.csv", "telemetry.csv"):
        assert (tmp_path / name).read_text() == (DATA / name).read_text()
