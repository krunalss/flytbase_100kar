"""What the web page gets from the server."""

import base64
import io
import re

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from drone_agent.ai import AIUnavailable, Groq
from drone_agent.models import Detection
from drone_agent.patrols import PATROLS
from drone_agent.snapshot import take_snapshot


@pytest.fixture(scope="module")
def web():
    app = pytest.importorskip("app")
    return TestClient(app.app)


@pytest.fixture(scope="module")
def snapshot(patrol_store):
    return take_snapshot(PATROLS["simulated"], patrol_store)


def test_the_snapshot_holds_the_whole_patrol(snapshot):
    assert len(snapshot["frames"]) == 44
    assert len(snapshot["alerts"]) == 5
    assert snapshot["days"] == ["2026-12-21", "2026-12-22"]
    assert set(snapshot["summaries"]) == {"all", *snapshot["days"]}


def test_positions_are_in_metres_from_the_dock(snapshot):
    at_the_gate = snapshot["frames"][0]
    assert (at_the_gate["x"], at_the_gate["y"]) == (-0.4, -62.9)
    assert "lat" not in at_the_gate


def test_the_snapshot_compares_the_days(snapshot):
    names = {card["id"]: card["label"] for card in snapshot["cards"]}
    changes = snapshot["changes"]["2026-12-22"]
    assert [names[id] for id in changes["still_here"]] == ["Silver sedan"]
    assert [names[id] for id in changes["not_seen"]] == ["White delivery van"]


def test_the_page_and_its_files_are_served(web):
    page = web.get("/")
    assert page.status_code == 200
    files = re.findall(r'(?:src|href)="(dashboard/[^"]+)"', page.text)
    assert len(files) >= 3
    assert all(web.get(f"/{file}").status_code == 200 for file in files)


def test_an_unknown_patrol_is_not_found(web):
    assert web.get("/api/patrols/nowhere").status_code == 404


def test_frames_can_be_filtered_by_object_and_day(web):
    trucks = web.get("/api/patrols/simulated/frames", params={"object": "truck"}).json()
    assert trucks == [24, 25, 26, 27, 28, 30]
    first_day = {"object": "truck", "day": "2026-12-21"}
    assert web.get("/api/patrols/simulated/frames", params=first_day).json() == []


def test_a_question_comes_back_with_its_evidence(web):
    question = {"text": "How many times did the blue Ford F150 enter today?"}
    answer = web.post("/api/patrols/simulated/ask", json=question).json()
    assert answer["text"].startswith("Blue Ford F150 entered 2 times")
    assert answer["frames"] == [24, 27]
    assert answer["written_by"] == "index"


def test_one_visitor_cannot_use_up_the_ai_limit(web, monkeypatch):
    import app

    monkeypatch.setattr(app, "NEW_ANSWERS_PER_HOUR", 1)
    monkeypatch.setattr(Groq, "_send", lambda self, request: "I saw nothing like that.")

    def who_answers(text: str) -> str:
        return web.post("/api/patrols/simulated/ask", json={"text": text}).json()["written_by"]

    assert who_answers("Did somebody steal a bicycle?") == "Groq"
    assert who_answers("Did somebody steal a ladder?") == "index"
    assert who_answers("Did somebody steal a bicycle?") == "Groq"  # saved, so it costs nothing


def test_the_examples_show_what_the_ai_wrote_without_a_key(web, monkeypatch):
    """After a change to the prompts or the data, scripts/save_ai_answers.py has to run again."""
    pytest.importorskip("wordllama")
    import app

    def no_key(self, request):
        raise AIUnavailable("GROQ_API_KEY is not set")

    monkeypatch.setattr(Groq, "_send", no_key)
    for desk in app.desks.values():
        assert {it["written_by"] for it in desk.snapshot["summaries"].values()} == {"Groq"}
        answers = [desk.analyst.ask(question).text for question in desk.patrol.questions]
        assert [text for text in answers if text.startswith("The closest frames are")] == []


def test_the_processor_takes_over_when_no_gpu_is_free(web, monkeypatch):
    import app

    class CarDetector:
        def find(self, picture):
            return [Detection("vehicle", "car", "car", confidence=0.9, box=(0.1, 0.1, 0.4, 0.3))]

    def no_gpu(picture):
        raise RuntimeError("You have used up your share of the GPU")

    monkeypatch.setattr(app, "detector", CarDetector())
    monkeypatch.setattr(app, "spare_detector", CarDetector())
    monkeypatch.setattr(app, "find_on_gpu", no_gpu)
    file = io.BytesIO()
    Image.new("RGB", (64, 48)).save(file, "JPEG")
    found = app.detect(base64.b64encode(file.getvalue()).decode())
    assert found["text"] == "1 car"
    assert found["objects"][0]["label"] == "car 90%"
