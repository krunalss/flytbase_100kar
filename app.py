"""The dashboard's web server. Hugging Face Spaces runs this file.

python app.py
"""

from __future__ import annotations

try:
    import spaces  # lends a Hugging Face GPU to one call at a time, and must come before torch

    on_gpu = spaces.GPU(duration=10)
except ImportError:

    def on_gpu(function):
        return function


import base64
import io
import time
from collections import defaultdict, deque
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from gradio import Error, Server
from PIL import Image
from pydantic import BaseModel, Field

from drone_agent.ai import Groq
from drone_agent.changes import whole_day
from drone_agent.detector import describe, load_detector
from drone_agent.patrols import PATROLS
from drone_agent.questions import Analyst
from drone_agent.search import FrameSearch, load_embedder
from drone_agent.snapshot import take_snapshot
from drone_agent.store import Store
from drone_agent.tryout import NewFrame, try_frames

DASHBOARD = Path(__file__).parent / "dashboard"
QUESTIONS_PER_HOUR = 20  # with AI, for each visitor, so nobody uses up the free limit alone


class Question(BaseModel):
    text: str


class Desk:
    """One patrol, watched by the agent when the server starts and ready for questions."""

    def __init__(self, name: str, ai: Groq):
        self.patrol = patrol = PATROLS[name]
        self.store = Store()
        for _ in patrol.watch(self.store):
            pass
        self.search = FrameSearch(self.store, load_embedder())
        self.search.index_new_frames()
        self.analyst = Analyst(patrol.settings, self.store, self.search, ai)
        self.analyst_without_ai = Analyst(patrol.settings, self.store, self.search)
        self.snapshot = take_snapshot(patrol, self.store, ai)


groq = Groq()
desks = {name: Desk(name, groq) for name in PATROLS}
detector = load_detector()
recent_questions: dict[str, deque[float]] = defaultdict(deque)
app = Server(title="Drone security analyst")


@app.get("/api/patrols")
def list_patrols() -> list[dict]:
    return [{"name": name, "title": patrol.title} for name, patrol in PATROLS.items()]


@app.get("/api/patrols/{name}")
def show_patrol(name: str) -> dict:
    return _desk(name).snapshot


@app.get("/api/patrols/{name}/frames")
def find_frames(
    name: str, text: str = "", object: str = "", zone: str = "", day: date | str = ""
) -> list[int]:
    """Ids of the frames that fit, in time order, or closest in meaning first if text is given."""
    desk = _desk(name)
    filters = {"object": object, "zone": zone, **(whole_day(day) if day else {})}
    if text.strip():
        found = desk.search.find(text[:300], limit=12, **filters)
    else:
        found = desk.store.frames(**filters)
    return [frame["id"] for frame in found]


@app.post("/api/patrols/{name}/ask")
def ask(name: str, question: Question, request: Request) -> dict:
    desk = _desk(name)
    analyst = desk.analyst if _may_use_ai(request) else desk.analyst_without_ai
    answer = analyst.ask(question.text)
    return {
        "text": answer.text,
        "frames": answer.frames,
        "written_by": answer.written_by,
        "query": str(answer.query) if answer.query else "",
    }


@app.post("/api/patrols/{name}/try")
def try_new_frames(
    name: str, frames: Annotated[list[NewFrame], Field(min_length=1, max_length=20)]
) -> dict:
    """What the agent does with frames that a visitor describes. Nothing is kept."""
    desk = _desk(name)
    if not all(desk.patrol.settings.zone(frame.zone) for frame in frames):
        raise HTTPException(422, "There is no such place")
    return try_frames(desk.patrol, desk.store, frames)


@app.api(name="detect")
@on_gpu
def detect(picture: str) -> dict:
    """Finds the people and vehicles in a picture, which arrives as base64 text."""
    if detector is None:
        raise Error("The detector is not installed here")
    found = detector.find(Image.open(io.BytesIO(base64.b64decode(picture))))
    objects = [
        {"kind": it.kind, "label": f"{it.type} {it.confidence:.0%}", "box": it.box} for it in found
    ]
    return {"text": describe(found), "objects": objects}


@app.get("/")
def page() -> FileResponse:
    return FileResponse(DASHBOARD / "index.html")


app.mount("/dashboard", StaticFiles(directory=DASHBOARD))
for name, patrol in PATROLS.items():
    if patrol.map:  # real footage: its pictures and the map
        app.mount(f"/footage/{name}", StaticFiles(directory=patrol.folder))


def _desk(name: str) -> Desk:
    if name not in desks:
        raise HTTPException(404, "There is no such patrol")
    return desks[name]


def _may_use_ai(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-for", "")
    visitor = forwarded.split(",")[0] or (request.client.host if request.client else "")
    times, now = recent_questions[visitor], time.time()
    while times and now - times[0] > 3600:
        times.popleft()
    if len(times) >= QUESTIONS_PER_HOUR:
        return False
    times.append(now)
    return True


if __name__ == "__main__":
    app.launch()
