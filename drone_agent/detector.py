"""Finds people and vehicles in a real picture with RT-DETR, an open model from Hugging Face.

This part needs requirements-detector.txt. Everything else works without it.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from .models import Detection
from .wording import count_of, join_words

if TYPE_CHECKING:
    from PIL.Image import Image

MODEL = "PekingU/rtdetr_v2_r18vd"

# The model knows 80 everyday things. These are the ones a security guard cares about.
TYPES = {
    "person": "person",
    "bicycle": "bicycle",
    "car": "car",
    "motorcycle": "motorbike",
    "bus": "bus",
    "truck": "truck",
}


class Detector:
    def __init__(self, device: str | None = None):
        import torch
        from transformers import AutoImageProcessor, AutoModelForObjectDetection

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.processor = AutoImageProcessor.from_pretrained(MODEL)
        self.model = AutoModelForObjectDetection.from_pretrained(MODEL).to(self.device).eval()

    def find(self, picture: Image, sure: float = 0.5) -> list[Detection]:
        """The people and vehicles in a picture, surest first. `sure` runs from 0 to 1."""
        inputs = self.processor(images=picture.convert("RGB"), return_tensors="pt")
        with self.torch.inference_mode():
            output = self.model(**inputs.to(self.device))
        # With a size of 1 by 1, the boxes come back as parts of the picture, from 0 to 1.
        [found] = self.processor.post_process_object_detection(output, sure, target_sizes=[(1, 1)])
        detections = []
        for score, label, box in zip(found["scores"], found["labels"], found["boxes"]):
            name = TYPES.get(self.model.config.id2label[label.item()])
            if name:
                corners = tuple(round(min(max(side, 0), 1), 4) for side in box.tolist())
                kind = "person" if name == "person" else "vehicle"
                sureness = round(score.item(), 3)
                detections.append(Detection(kind, name, name, confidence=sureness, box=corners))
        return detections


def load_detector() -> Detector | None:
    """The detector, or None when its packages are missing or its weights cannot be downloaded."""
    try:
        return Detector()
    except (ImportError, OSError):
        return None


def describe(detections: list[Detection]) -> str:
    """ "3 cars, 1 truck and 2 people"."""
    counts = Counter(seen.type for seen in detections).most_common()
    return join_words([count_of(number, name) for name, number in counts]) or "Nobody around"
