"""Turns three minutes of the AU-AIR drone recordings into the real footage patrol in data/auair/.

Download images.zip and annotations.zip from https://bozcani.github.io/auairdataset, install
requirements-detector.txt, and run:

    GROQ_API_KEY=... python scripts/prepare_footage.py images.zip annotations.zip

The clip has five pictures a second. The detector looks at all of them, and the tracker follows each
person and vehicle on the map. A vision model then looks at each one once, for its colour or
clothes, and describes the picture in which it first shows up. The agent gets one picture a second.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import degrees
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drone_agent.ai import AIUnavailable, Groq
from drone_agent.camera import GroundView
from drone_agent.detector import Detector
from drone_agent.models import Detection, Telemetry
from drone_agent.settings import CAR_PARK, ROOT, Settings
from drone_agent.tracker import Track, Tracker
from drone_agent.vision import caption, close_up, look
from drone_agent.wording import count_of, join_words

OUTPUT = ROOT / "data" / "auair"
RECORDING, FIRST, LAST = "frame_20190829091111_x", 2263, 3225
START = datetime(2019, 8, 29, 9, 11, 11)
KEEP_EVERY = 5  # one picture a second
SIZE = (1280, 720)


@dataclass
class Shot:
    """One picture of the clip."""

    number: int
    reading: Telemetry
    found: list[Detection] = field(default_factory=list)


class Pictures:
    def __init__(self, path: str):
        self.zip = zipfile.ZipFile(path)

    def open(self, shot: Shot) -> Image.Image:
        file = self.zip.read(f"images/{RECORDING}_{shot.number:07}.jpg")
        return Image.open(io.BytesIO(file)).convert("RGB")


def main(images: str, annotations: str) -> None:
    pictures, shots, settings = Pictures(images), read_shots(annotations), Settings.load(CAR_PARK)
    detect(pictures, shots)
    ai = Groq(record=True)
    for track in follow(shots, settings):
        learn_looks(ai, pictures, shots, track)
    save(ai, pictures, [shot for shot in shots if shot.number % KEEP_EVERY == 0], settings)


def read_shots(annotations: str) -> list[Shot]:
    """The telemetry of the clip. AU-AIR also has labelled boxes, which are not used here."""
    with zipfile.ZipFile(annotations) as file:
        rows = json.loads(file.read("annotations.json"))["annotations"]
    shots = []
    for row in rows:
        recording, number = row["image_name"].removesuffix(".jpg").rsplit("_", 1)
        if recording == RECORDING and FIRST <= int(number) <= LAST:
            reading = Telemetry(
                time=START + timedelta(milliseconds=round(row["time"]["ms"])),
                lat=row["latitude"],
                lon=row["longtitude"],  # spelled like this in the data
                altitude_m=row["altitude"] / 1000,
                heading=degrees(row["angle_psi"]) % 360,
            )
            shots.append(Shot(int(number), reading))
    return sorted(shots, key=lambda shot: shot.number)


def detect(pictures: Pictures, shots: list[Shot]) -> None:
    detector, start = Detector(), time.time()
    for done, shot in enumerate(shots, start=1):
        shot.found = detector.find(pictures.open(shot))
        if done % 100 == 0 or done == len(shots):
            print(f"{done} of {len(shots)} pictures searched, {time.time() - start:.0f} s")


def follow(shots: list[Shot], settings: Settings) -> list[Track]:
    """Work out where on the map each thing is, and which are the same from picture to picture."""
    ground, tracker = GroundView(settings), Tracker()
    for shot in shots:
        shot.found = [seen for seen in shot.found if ground.believable(seen, shot.reading)]
        for seen in shot.found:
            seen.spot = ground.spot(seen.box, shot.reading)
        tracker.follow(shot.reading.time, shot.found)
        shot.found = []
    tracks = [track for track in tracker.tracks if track.is_real]
    at = {shot.reading.time: shot for shot in shots}
    for track in tracks:
        track.fill_gaps(list(at))
        for moment, seen in track.sightings:
            seen.activity = track.activity(moment)
            at[moment].found.append(seen)
    print(f"Followed {len(tracks)} people and vehicles")
    return tracks


def learn_looks(ai: Groq, pictures: Pictures, shots: list[Shot], track: Track) -> None:
    """One look at the best pictures of a person or vehicle says how to describe it."""
    at = {shot.reading.time: shot for shot in shots}
    close_ups = [close_up(pictures.open(at[time]), seen.box) for time, seen in best_views(track)]
    looks = patiently(look, ai, close_ups, track.kind)
    print(track.number, track.kind, looks)
    for _, seen in track.sightings:
        for name, value in looks.items():
            setattr(seen, name, value)


def best_views(track: Track, most: int = 3) -> list[tuple[datetime, Detection]]:
    """Its surest sightings that are at least two seconds apart, if possible not cut off."""
    whole = [it for it in track.sightings if min(it[1].box) > 0.005 and max(it[1].box) < 0.995]
    best: list[tuple[datetime, Detection]] = []
    for moment, seen in sorted(whole or track.sightings, key=lambda it: -it[1].confidence):
        if all(abs(moment - other) >= timedelta(seconds=2) for other, _ in best):
            best.append((moment, seen))
    return best[:most]


def save(ai: Groq, pictures: Pictures, shots: list[Shot], settings: Settings) -> None:
    (OUTPUT / "frames").mkdir(parents=True, exist_ok=True)
    frames, telemetry, detections, known = [], [], [], set()
    for number, shot in enumerate(shots, start=1):
        picture, reading, name = pictures.open(shot), shot.reading, f"{shot.number:07}.webp"
        picture.resize(SIZE).save(OUTPUT / "frames" / name, quality=72, method=6)
        words, writer = in_words(shot.found, settings), ""
        if new := {seen.track for seen in shot.found} - known:
            known |= new
            words, writer = patiently(caption, ai, picture.resize(SIZE), words), "Groq"
            print(f"Frame {number}: {words}")
        moment = f"{reading.time:%Y-%m-%dT%H:%M:%S}"
        frames.append((number, moment, words, writer, name))
        place = (f"{reading.lat:.7f}", f"{reading.lon:.7f}", f"{reading.altitude_m:.2f}")
        telemetry.append((moment, *place, f"{reading.heading:.1f}"))
        for it in sorted(shot.found, key=lambda it: (it.kind, it.track)):
            looks = (it.type, it.name, it.colour, it.clothing, it.activity, it.confidence)
            spot, box = (f"{metres:.2f}" for metres in it.spot), (round(side, 4) for side in it.box)
            detections.append((number, it.track, *looks, *spot, *box))
    write("frames", "frame time description described_by image", frames)
    write("telemetry", "time lat lon altitude_m heading", telemetry)
    columns = "frame track type name colour clothing activity confidence x y left top right bottom"
    write("detections", columns, detections)


def in_words(found: list[Detection], settings: Settings) -> str:
    """ "Person in white shirt walking at the driveway. Blue lorry driving on the road."."""
    groups: dict[tuple[str, str], Counter] = {}
    for seen in sorted(found, key=lambda it: (it.kind, it.activity, it.track)):
        zone = settings.zone(settings.zone_at(*seen.spot))
        place = f"{'on' if zone.public else 'at'} the {zone.name}"
        groups.setdefault((seen.activity, place), Counter())[seen.label] += 1
    sentences = []
    for (activity, place), labels in groups.items():
        things = join_words([count_of(n, name) if n > 1 else name for name, n in labels.items()])
        sentences.append(f"{things[0]}{things[1:].lower()} {activity} {place}.")
    return " ".join(sentences) or "No people or vehicles in view."


def patiently(ask, *arguments):
    """The free limit of the vision model allows about three pictures a minute."""
    while True:
        try:
            return ask(*arguments)
        except AIUnavailable as error:
            print(f"Waiting: {error}")
            time.sleep(20)


def write(name: str, columns: str, rows: list[tuple]) -> None:
    with open(OUTPUT / f"{name}.csv", "w", newline="", encoding="utf-8") as file:
        csv.writer(file, lineterminator="\n").writerows([columns.split(), *rows])


if __name__ == "__main__":
    main(*sys.argv[1:])
