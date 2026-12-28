"""The whole simulated patrol, start to finish."""

import importlib.util

import pytest
from helpers import SETTINGS

from drone_agent.agent import SecurityAgent
from drone_agent.feeds import merge, read_frames, read_telemetry
from drone_agent.settings import ROOT
from drone_agent.store import Store

DATA = ROOT / "data" / "simulated"


@pytest.fixture(scope="module")
def store():
    store = Store()
    feed = merge(read_telemetry(DATA / "telemetry.csv"), read_frames(DATA / "frames.csv"))
    for _ in SecurityAgent(SETTINGS, store).run(feed):
        pass
    return store


def test_the_alerts_are_exactly_these(store):
    assert [alert["text"] for alert in store.alerts()] == [
        "Person loitering at main gate, 00:01.",
        "Person climbing back fence, 00:03.",
        "Red hatchback entered 3 times today, 20:20.",
        "Grey van at garage after hours, 22:45.",
        "Drone battery at 19%, 22:46.",
    ]


def test_every_frame_is_indexed_with_a_known_zone(store):
    frames = store.frames()
    assert len(frames) == len(read_frames(DATA / "frames.csv"))
    assert all(SETTINGS.zone(frame["zone"]) for frame in frames)


def test_the_drone_was_where_the_frame_says(store):
    for frame in store.frames():
        named = {item["zone"] for item in frame["objects"]}
        assert named <= {frame["zone"]}, frame["description"]


def test_the_f150_is_in_the_log_at_noon(store):
    log = [event["text"] for event in store.events(object="truck")]
    assert "Blue Ford F150 spotted at garage, 12:00." in log


def test_the_data_files_match_the_script_that_makes_them(tmp_path):
    path = ROOT / "scripts" / "make_simulated_patrol.py"
    spec = importlib.util.spec_from_file_location("make_simulated_patrol", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    script.main(tmp_path)
    for name in ("frames.csv", "telemetry.csv"):
        assert (tmp_path / name).read_text() == (DATA / name).read_text()
