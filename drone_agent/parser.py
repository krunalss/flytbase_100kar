"""Reads a text frame such as "Blue Ford F150 entering through the gate".

In the simulation a sentence stands in for the picture. This parser plays the part
that the object detector plays on real footage: it finds the people and vehicles.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace

from .models import Detection
from .settings import Zone

# The word used in a frame -> the general type we index it under.
VEHICLES = {
    "pickup truck": "truck",
    "pickup": "truck",
    "truck": "truck",
    "lorry": "truck",
    "delivery van": "van",
    "van": "van",
    "sedan": "car",
    "hatchback": "car",
    "suv": "car",
    "taxi": "car",
    "car": "car",
    "motorbike": "motorbike",
    "motorcycle": "motorbike",
    "scooter": "motorbike",
    "bicycle": "bicycle",
    "bike": "bicycle",
    "bus": "bus",
    "trailer": "trailer",
    "vehicle": "vehicle",
}
MODELS = {
    "ford f150": ("Ford F150", "truck"),
    "f150": ("Ford F150", "truck"),
    "ford f-150": ("Ford F150", "truck"),
    "toyota hilux": ("Toyota Hilux", "truck"),
    "tata ace": ("Tata Ace", "truck"),
    "ford transit": ("Ford Transit", "van"),
    "mercedes sprinter": ("Mercedes Sprinter", "van"),
    "toyota corolla": ("Toyota Corolla", "car"),
    "honda city": ("Honda City", "car"),
    "maruti swift": ("Maruti Swift", "car"),
    "tesla model 3": ("Tesla Model 3", "car"),
}
PEOPLE = {
    "security guard": "security guard",
    "guard": "security guard",
    "delivery driver": "driver",
    "truck driver": "driver",
    "van driver": "driver",
    "driver": "driver",
    "worker": "worker",
    "visitor": "visitor",
    "person": "person",
    "people": "person",
    "man": "person",
    "men": "person",
    "woman": "person",
    "women": "person",
    "intruder": "person",
    "pedestrian": "person",
}
COLOURS = "black|white|grey|gray|silver|red|blue|green|yellow|orange|brown"
GARMENTS = "hoodie|jacket|coat|vest|overalls|uniform|shirt|cap|raincoat"
NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

# First match wins. "loitering" becomes "standing": the agent decides what counts
# as loitering from how long someone stays, not from a word in one frame.
ACTIVITIES = [
    (
        "leaving",
        r"leav(?:es|ing)|exit(?:s|ing)|depart(?:s|ing)|driv(?:es|ing) out|walk(?:s|ing) out",
    ),
    (
        "entering",
        r"enter(?:s|ing)|arriv(?:es|ing)|pull(?:s|ing) in|driv(?:es|ing) in|walk(?:s|ing) in\b",
    ),
    ("climbing", r"climb(?:s|ing)"),
    ("unloading", r"unload(?:s|ing)"),
    ("loading", r"load(?:s|ing)"),
    ("running", r"runs|running"),
    ("walking", r"walk(?:s|ing)"),
    ("parked", r"park(?:ed|s|ing)"),
    ("driving", r"driv(?:es|ing)|turn(?:s|ing) around"),
    ("standing", r"stand(?:s|ing)|wait(?:s|ing)|loiter(?:s|ing)|linger(?:s|ing)|sit(?:s|ting)"),
]


def _any_of(words: Iterable[str], plural: bool = False) -> str:
    longest_first = sorted(words, key=len, reverse=True)
    return "|".join(re.escape(word) + ("(?:es|s)?" if plural else "") for word in longest_first)


# People come before vehicles so that "truck driver" is a person, not a truck.
OBJECT = re.compile(
    rf"\b(?:(?P<person>{_any_of(PEOPLE, plural=True)})"
    rf"|(?P<model>{_any_of(MODELS)})(?:\s+(?:{_any_of(VEHICLES)}))?"
    rf"|(?P<vehicle>{_any_of(VEHICLES, plural=True)}))\b",
    re.IGNORECASE,
)
COLOUR = re.compile(rf"\b((?:dark |light )?(?:{COLOURS}))\b", re.IGNORECASE)
CLOTHING = re.compile(
    rf"\b(?:in|wearing)\s+(?:an?\s+|the\s+)?((?:[\w-]+\s+){{0,2}}?(?:{GARMENTS}))s?\b",
    re.IGNORECASE,
)
# "two dark cars", but not the time in "at 10 pm a car" or "12:00 car".
_NUMBER = re.compile(
    rf"(?<![\w:])({'|'.join(NUMBERS)}|[1-9]\d?)(?:\s+(?!(?:an?|the|am|pm)\b)[\w-]+){{0,2}}\s*$",
    re.IGNORECASE,
)
_ABSENT = re.compile(r"\b(?:no|without any)\s+(?:[\w-]+\s+){0,2}$", re.IGNORECASE)
_ALSO_ABSENT = re.compile(r"\s*(?:or|nor|and)\s+(?:[\w-]+\s+){0,2}$", re.IGNORECASE)
_JOINED = re.compile(r"\s*(?:,|and\b|or\b|&)", re.IGNORECASE)


def parse(description: str, zones: Iterable[Zone] = ()) -> list[Detection]:
    """Find every person and vehicle that the sentence mentions."""
    zones = tuple(zones)
    found: list[Detection] = []
    for clause in re.split(r"[;.]", description):
        found.extend(_parse_clause(clause, zones))
    return found


def _parse_clause(clause: str, zones: tuple[Zone, ...]) -> list[Detection]:
    mentions = list(OBJECT.finditer(clause))
    found: list[Detection] = []
    absent = False  # True inside "no people or vehicles"
    for i, mention in enumerate(mentions):
        before = clause[mentions[i - 1].end() if i else 0 : mention.start()]
        after = clause[mention.end() : mentions[i + 1].start() if i + 1 < len(mentions) else None]
        absent = bool(_ABSENT.search(before) or (absent and _ALSO_ABSENT.match(before)))
        if absent:
            continue
        detection = _describe(mention, before, after, zones)
        if detection.activity is None and _JOINED.match(after):
            # "a truck and a van parked": the truck is parked too
            detection.activity = _activity(clause[mention.end() :])
        number = _NUMBER.search(before)
        count = 1 if number is None else NUMBERS.get(number[1].lower()) or int(number[1])
        found.extend(replace(detection) for _ in range(count))
    return found


def _describe(
    mention: re.Match[str], before: str, after: str, zones: tuple[Zone, ...]
) -> Detection:
    activity, zone = _activity(after), _named_zone(after, zones)
    if mention["person"]:
        clothing = CLOTHING.search(after)
        return Detection(
            kind="person",
            type="person",
            name=PEOPLE[singular(mention["person"], PEOPLE)],
            clothing=clothing[1].lower() if clothing else None,
            activity=activity,
            zone=zone,
        )
    if mention["model"]:
        model, vehicle_type = MODELS[mention["model"].lower()]
        name = vehicle_type
    else:
        model = None
        name = singular(mention["vehicle"], VEHICLES)
        vehicle_type = VEHICLES[name]
    colours = COLOUR.findall(before)
    return Detection(
        kind="vehicle",
        type=vehicle_type,
        name="SUV" if name == "suv" else name,
        colour=colours[-1].lower().replace("gray", "grey") if colours else None,
        model=model,
        activity=activity,
        zone=zone,
    )


def _activity(text: str) -> str | None:
    return next(
        (name for name, words in ACTIVITIES if re.search(rf"\b(?:{words})", text, re.I)), None
    )


def _named_zone(text: str, zones: tuple[Zone, ...]) -> str | None:
    return next((zone.name for zone in zones if re.search(zone_words(zone), text, re.I)), None)


def zone_words(zone: Zone) -> str:
    """A pattern for the zone's name and its other names."""
    return rf"\b(?:{_any_of((zone.name, *zone.words))})\b"


def singular(word: str, known: dict[str, str]) -> str:
    word = word.lower()
    return next(form for form in (word, word[:-1], word[:-2]) if form in known)
