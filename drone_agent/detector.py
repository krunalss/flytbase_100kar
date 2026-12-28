"""Finds people and vehicles in a picture taken by a drone.

The model is TinyFormer-S from Hugging Face, trained on VisDrone: thousands of pictures taken from
drones. A model trained on everyday photos misses most of what is seen from above.

This part needs requirements-detector.txt. Everything else works without it.
"""

from __future__ import annotations

import os
from collections import Counter
from typing import TYPE_CHECKING

from .models import Box, Detection
from .wording import count_of, join_words

if TYPE_CHECKING:
    from PIL.Image import Image

MODEL = ("LibreYOLO/LibreTinyFormers-visdrone", "LibreTinyFormers-visdrone.pt")

# The names that the model uses, and ours.
TYPES = {
    "pedestrian": "person",
    "people": "person",
    "bicycle": "bicycle",
    "car": "car",
    "van": "van",
    "truck": "truck",
    "tricycle": "three-wheeler",
    "awning-tricycle": "three-wheeler",
    "bus": "bus",
    "motor": "motorbike",
}
SURE_ENOUGH = {"person": 0.35, "vehicle": 0.5}  # people are tiny from above, so accept less


class Detector:
    def __init__(self, device: str | None = None):
        # Compiling a faster kernel for the GPU would take longer than the one picture it is for.
        os.environ.setdefault("LIBREYOLO_TRITON_MSDA", "0")
        import torch
        from huggingface_hub import hf_hub_download
        from libreyolo import LibreYOLO

        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model = LibreYOLO(hf_hub_download(*MODEL), device=self.device)

    def find(self, picture: Image) -> list[Detection]:
        """The people and vehicles in a picture, surest first."""
        result = self.model.predict(picture.convert("RGB"), conf=min(SURE_ENOUGH.values()))
        found = []
        for label, sureness, box in zip(
            result.boxes.cls.tolist(), result.boxes.conf.tolist(), result.boxes.xyxyn.tolist()
        ):
            name = TYPES[result.names[int(label)]]
            kind = "person" if name == "person" else "vehicle"
            corners = tuple(round(min(max(side, 0), 1), 4) for side in box)
            found.append(Detection(kind, name, name, confidence=round(sureness, 3), box=corners))
        return without_doubles(it for it in found if it.confidence >= SURE_ENOUGH[it.kind])


def load_detector(device: str | None = None) -> Detector | None:
    """The detector, or None when its packages are missing or its weights cannot be downloaded."""
    try:
        return Detector(device)
    except (ImportError, OSError):
        return None


def without_doubles(found: list[Detection]) -> list[Detection]:
    """The model can call one thing both a car and a van. The surest name wins."""
    kept: list[Detection] = []
    for seen in sorted(found, key=lambda it: -it.confidence):
        if not any(it.kind == seen.kind and _overlap(it.box, seen.box) > 0.6 for it in kept):
            kept.append(seen)
    return kept


def describe(detections: list[Detection]) -> str:
    """ "3 cars, 1 truck and 2 people"."""
    counts = Counter(seen.type for seen in detections).most_common()
    return join_words([count_of(number, name) for name, number in counts]) or "Nobody around"


def _overlap(a: Box, b: Box) -> float:
    """How much of the smaller box lies inside the other one, from 0 to 1."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((box[2] - box[0]) * (box[3] - box[1]) for box in (a, b))
    return max(width, 0) * max(height, 0) / smaller if smaller else 0
