"""Describes what the detector found, with a vision model on Groq.

The detector says where things are, but only that they are a "car" or a "person". One look at each
of them adds its colour or clothes to the property memory. That is one request for each new thing,
not one for each frame, so it stays within the free limit.
"""

from __future__ import annotations

import base64
import io
from typing import TYPE_CHECKING

from .ai import VISION, Groq
from .models import Box

if TYPE_CHECKING:
    from PIL.Image import Image

COLOURS = "black, white, grey, silver, red, blue, green, yellow, orange, brown"
VEHICLE = f"""You see one to three pictures of the same vehicle, side by side. A drone took them
from straight above, and the vehicle is in the middle of each picture. Answer with JSON:
{{"type": "car", "van", "truck", "bus", "motorbike" or "bicycle",
 "name": what a security guard would call it, in one or two lower-case words, such as "hatchback",
 "SUV", "estate car", "delivery van" or "lorry",
 "colour": the colour of its bodywork, one of: {COLOURS}}}"""
PERSON = f"""You see one to three pictures of the same person, side by side. A drone took them from
straight above, and the person is in the middle of each picture. Answer with JSON:
{{"clothing": the colour and kind of what they wear on their upper body, such as "red jacket", with
 one of these colours: {COLOURS}}}"""
FRAME = """\
This picture was taken by a security drone, from straight above. The text says who and what
is in it. That was checked before, so keep its colours and numbers. Write one sentence for the
security log, with at most 30 words: who and what is there, what they do, and one thing nearby that
helps to find the place, such as a building, a tree or a bin. Add only what you can see. Do not
mention the drone, brand names or number plates."""


def look(ai: Groq, close_ups: list[Image], kind: str) -> dict:
    """The looks of one person or vehicle: its colour and name, or its clothing."""
    question = PERSON if kind == "person" else VEHICLE
    return ai.ask_json(question, [_part(side_by_side(close_ups))], model=VISION)


def caption(ai: Groq, picture: Image, known: str) -> str:
    """One sentence about a frame. `known` is what the detector and the map already say."""
    return ai.ask(FRAME, [{"type": "text", "text": known}, _part(picture)], model=VISION)


def close_up(picture: Image, box: Box, size: int = 300) -> Image:
    """A square around a box, with some room. What lies outside the picture is black."""
    left, top = box[0] * picture.width, box[1] * picture.height
    right, bottom = box[2] * picture.width, box[3] * picture.height
    half = 0.65 * max(right - left, bottom - top)
    x, y = (left + right) / 2, (top + bottom) / 2
    square = tuple(round(side) for side in (x - half, y - half, x + half, y + half))
    return picture.crop(square).resize((size, size))


def side_by_side(pictures: list[Image]) -> Image:
    width, height = pictures[0].size
    strip = pictures[0].resize((width * len(pictures), height))  # only to get a canvas
    for place, picture in enumerate(pictures):
        strip.paste(picture, (place * width, 0))
    return strip


def _part(picture: Image) -> dict:
    file = io.BytesIO()
    picture.save(file, "JPEG", quality=85)
    address = f"data:image/jpeg;base64,{base64.b64encode(file.getvalue()).decode()}"
    return {"type": "image_url", "image_url": {"url": address}}
