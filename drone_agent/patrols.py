"""The recorded patrols that come with the project, ready to run through the agent."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .agent import Result, SecurityAgent
from .feeds import add_detections, merge, read_frames, read_telemetry
from .settings import CAR_PARK, MAPLE_YARD, ROOT, Settings
from .store import Store


@dataclass(frozen=True)
class Patrol:
    title: str
    config: Path
    folder: Path  # holds frames.csv and telemetry.csv, and detections.csv for real footage
    about: str = ""
    map: str | None = None  # a picture of the whole flying area, in the folder
    questions: tuple[str, ...] = ()  # examples to ask
    tries: tuple[tuple[str, str, str], ...] = ()  # example frames: time, zone and sentence

    @property
    def settings(self) -> Settings:
        return Settings.load(self.config)

    def watch(self, store: Store) -> Iterator[Result]:
        """Play the patrol through the agent, one frame or telemetry reading at a time."""
        telemetry = read_telemetry(self.folder / "telemetry.csv")
        frames = read_frames(self.folder / "frames.csv")
        if (detections := self.folder / "detections.csv").exists():
            add_detections(frames, detections)
        return SecurityAgent(self.settings, store).run(merge(telemetry, frames))

    def index(self) -> Store:
        """The index after the whole patrol. That takes less than a second."""
        store = Store()
        for _ in self.watch(store):
            pass
        return store


PATROLS = {
    "real": Patrol(
        title="Real drone footage",
        config=CAR_PARK,
        folder=ROOT / "data" / "auair",
        about="Three minutes above an office car park in Aarhus, Denmark, with the drone's own "
        "telemetry. From the AU-AIR dataset by Bozcan and Kayacan (2020), for non-commercial use. "
        "The map is stitched from the video.",
        map="map.webp",
        questions=(
            "What objects were in the video?",
            "Show all truck events",
            "How many vehicles passed by?",
            "Which cars are parked?",
            "What did the person in the white shirt do?",
            "Did the drone fly safely?",
            "Where are the blue bins?",
        ),
    ),
    "simulated": Patrol(
        title="Simulated patrol",
        config=MAPLE_YARD,
        folder=ROOT / "data" / "simulated",
        about="Two days at a made-up property. Each frame is a sentence, and the pictures are "
        "drawn from it.",
        questions=(
            "What objects were in the video?",
            "How many times did the blue Ford F150 enter today?",
            "Who was at the main gate at midnight?",
            "What changed since yesterday?",
            "Did anyone try to break in?",
            "What was the person in the dark hoodie doing?",
            "Was the grey van here before?",
        ),
        tries=(
            ("00:00", "main gate", "Person in red jacket standing at the main gate"),
            ("00:01", "main gate", "Person in red jacket still standing at the main gate"),
            ("12:00", "garage", "Blue Ford F150 parked at the garage"),
            ("23:30", "garage", "Black pickup truck parked at the garage"),
        ),
    ),
}
