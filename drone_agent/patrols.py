"""The recorded patrols that come with the project, ready to run through the agent."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .agent import Result, SecurityAgent
from .feeds import merge, read_frames, read_telemetry
from .settings import MAPLE_YARD, ROOT, Settings
from .store import Store


@dataclass(frozen=True)
class Patrol:
    title: str
    config: Path
    folder: Path  # holds frames.csv and telemetry.csv
    about: str = ""
    questions: tuple[str, ...] = ()  # examples to ask
    tries: tuple[tuple[str, str, str], ...] = ()  # example frames: time, zone and sentence

    @property
    def settings(self) -> Settings:
        return Settings.load(self.config)

    def watch(self, store: Store) -> Iterator[Result]:
        """Play the patrol through the agent, one frame or telemetry reading at a time."""
        telemetry = read_telemetry(self.folder / "telemetry.csv")
        frames = read_frames(self.folder / "frames.csv")
        return SecurityAgent(self.settings, store).run(merge(telemetry, frames))


PATROLS = {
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
