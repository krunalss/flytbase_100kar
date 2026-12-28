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
from contextvars import ContextVar
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from gradio import Error, Server
from PIL import Image
from pydantic import BaseModel, Field

from drone_agent.ai import AIUnavailable, Groq
from drone_agent.changes import whole_day
from drone_agent.detector import describe, load_detector
from drone_agent.models import Detection
from drone_agent.patrols import PATROLS
from drone_agent.questions import Analyst
from drone_agent.search import FrameSearch, load_embedder
from drone_agent.snapshot import take_snapshot
from drone_agent.store import Store
from drone_agent.tryout import NewFrame, try_frames

DASHBOARD = Path(__file__).parent / "dashboard"
NEW_ANSWERS_PER_HOUR = 20  # from Groq, for each visitor

visitor: ContextVar[str] = ContextVar("visitor", default="")  # who is asking right now


class Question(BaseModel):
    text: str


class SharedGroq(Groq):
    """Saved answers are free for everyone. New ones are limited for each visitor, so nobody uses
    up the free daily limit alone. After that, the index answers without AI."""

    def _new_answer(self, request: dict) -> str:
        if visitor.get() and not _may_ask_more(visitor.get()):
            raise AIUnavailable("This visitor has asked a lot in the last hour")
        return super()._new_answer(request)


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
        self.snapshot = take_snapshot(patrol, self.store, ai)


groq = SharedGroq()
desks = {name: Desk(name, groq) for name in PATROLS}
detector = load_detector()
# Each visitor may borrow the GPU for a few minutes a day. After that, the processor does the work.
spare_detector = load_detector("cpu") if detector and detector.device != "cpu" else detector
new_answers: dict[str, deque[float]] = defaultdict(deque)  # when each visitor got them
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
    forwarded = request.headers.get("x-forwarded-for", "")
    visitor.set(forwarded.split(",")[0] or (request.client.host if request.client else "unknown"))
    answer = _desk(name).analyst.ask(question.text)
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


@on_gpu
def find_on_gpu(picture: Image.Image) -> list[Detection]:
    return detector.find(picture)


@app.api(name="detect")
def detect(picture: str) -> dict:
    """Finds the people and vehicles in a picture, which arrives as base64 text."""
    if detector is None:
        raise Error("The detector is not installed here")
    image = Image.open(io.BytesIO(base64.b64decode(picture)))
    try:
        found = find_on_gpu(image)
    except Exception as error:  # no GPU is free, or this visitor has used up their share
        print(f"Using the processor instead of the GPU: {error}")
        found = spare_detector.find(image)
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


def _may_ask_more(who: str) -> bool:
    times, now = new_answers[who], time.time()
    while times and now - times[0] > 3600:
        times.popleft()
    if len(times) >= NEW_ANSWERS_PER_HOUR:
        return False
    times.append(now)
    return True


if __name__ == "__main__":
    app.launch()
