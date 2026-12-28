"""Stitches the pictures of the real footage into one map of the property, seen from above.

    python scripts/stitch_map.py

It needs requirements-detector.txt, and the files that prepare_footage.py wrote. The telemetry says
roughly where on the map each picture belongs. Details that two pictures share, such as the lines of
the parking bays, then have to land on the same spot. That gives thousands of equations, and their
best solution puts all pictures exactly in place. Each spot of the map gets the middle colour of all
pictures that show it, so whatever moved is gone.
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drone_agent.camera import GroundView
from drone_agent.feeds import add_detections, read_frames, read_telemetry
from drone_agent.models import Frame, Telemetry
from drone_agent.settings import CAR_PARK, ROOT, Settings

FOLDER = ROOT / "data" / "auair"
WIDTH, HEIGHT = 960, 540  # of a picture while we work on it
PIXELS = 26  # for each metre of the map
EDGE = 14  # the outer pixels of a picture are not used
NEAR = 8  # metres: pictures this close together are compared
POINTS = 12  # shared details that count for each pair of pictures
TRUST = 0.3  # how much the telemetry counts, compared with a shared detail

SETTINGS = Settings.load(CAR_PARK)
GROUND = GroundView(SETTINGS)
SIZE = tuple(round((side[1] - side[0]) * PIXELS) for side in (SETTINGS.x, SETTINGS.y))


def main() -> None:
    frames, readings = read_frames(FOLDER / "frames.csv"), read_telemetry(FOLDER / "telemetry.csv")
    add_detections(frames, FOLDER / "detections.csv")
    pictures = [load(frame) for frame in frames]
    rough = rough_places(frames, readings)
    shared = shared_details(pictures, rough)
    print(f"{len(shared)} pairs of pictures share details")
    for _ in range(2):  # a few pairs are wrong, and stand out once the rest is in place
        places = solve(rough, shared)
        shared = [pair for pair in shared if misfit(pair, places) < 6]
    print(f"{len(shared)} pairs fit, on average within {average_misfit(shared, places):.1f} pixels")
    linked = {number for i, j, _, _ in shared for number in (i, j)}
    print(f"{len(linked)} of {len(frames)} pictures are on the map")
    save([(pictures[i], places[i]) for i in sorted(linked)])


def load(frame: Frame) -> np.ndarray:
    picture = cv2.imread(str(FOLDER / "frames" / frame.image))
    return cv2.resize(picture, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)


def to_pixels(x: float, y: float) -> tuple[float, float]:
    return (x - SETTINGS.x[0]) * PIXELS, (SETTINGS.y[1] - y) * PIXELS


def rough_places(frames: list[Frame], readings: list[Telemetry]) -> np.ndarray:
    """For each picture the numbers a, b, c and d. See `lay` for what they do."""
    places, drift = [], np.zeros(2)
    for frame, reading in zip(frames, readings):
        for seen in frame.detections:  # the tracker already found how far off the GPS was
            drift = np.subtract(GROUND.spot(seen.box, reading), seen.spot)
        corner = to_pixels(*GROUND.spot((0, 0, 0, 0), reading) - drift)
        other = to_pixels(*GROUND.spot((1, 0, 1, 0), reading) - drift)
        places.append((*np.subtract(other, corner) / WIDTH, *corner))
    return np.array(places)


def lay(place: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Pixels of a picture as pixels of the map: turned, made larger or smaller, and moved."""
    a, b, c, d = place
    return points @ np.array([[a, b], [-b, a]]) + (c, d)


def shared_details(pictures: list[np.ndarray], places: np.ndarray) -> list[tuple]:
    """Pairs of pictures, with where the same details are in the one and in the other."""
    sift = cv2.SIFT_create(1500, contrastThreshold=0.02)
    details = [sift.detectAndCompute(picture, usable(picture)) for picture in pictures]
    middles = np.array([lay(place, np.array([WIDTH / 2, HEIGHT / 2])) for place in places])
    shared = []
    for i in range(len(pictures)):
        for j in range(i + 1, len(pictures)):
            close = np.hypot(*(middles[i] - middles[j])) < NEAR * PIXELS
            if close and (j - i <= 3 or (i + j) % 7 == 0):  # not all pairs, there are too many
                if (points := same_points(details[i], details[j], places[i], places[j])) is None:
                    continue
                shared.append((i, j, *points))
    return shared


def same_points(ours, theirs, our_place, their_place) -> tuple[np.ndarray, np.ndarray] | None:
    """Points that look alike, close to each other on the map, and agree on how to move."""
    if len(ours[0]) < POINTS or len(theirs[0]) < POINTS:
        return None
    pairs = [
        (ours[0][best.queryIdx].pt, theirs[0][best.trainIdx].pt)
        for best, second in cv2.BFMatcher().knnMatch(ours[1], theirs[1], k=2)
        if best.distance < 0.75 * second.distance  # much more alike than any other detail
    ]
    if len(pairs) < POINTS:
        return None
    a, b = (np.array(points) for points in zip(*pairs))
    near = np.hypot(*(lay(our_place, a) - lay(their_place, b)).T) < 3 * PIXELS
    a, b = a[near], b[near]
    if len(a) < POINTS:
        return None
    _, agree = cv2.estimateAffinePartial2D(a, b, ransacReprojThreshold=3)
    agree = agree.ravel().astype(bool)
    if agree.sum() < POINTS:
        return None
    some = np.linspace(0, agree.sum() - 1, POINTS).astype(int)
    return a[agree][some], b[agree][some]


def solve(rough: np.ndarray, shared: list[tuple]) -> np.ndarray:
    """The places where shared details end up closest together, and not far from the telemetry."""
    rows = 2 * (len(shared) * POINTS + 2 * len(rough))
    left, right, row = np.zeros((rows, rough.size), np.float32), np.zeros(rows, np.float32), 0

    def add(i: int, points: np.ndarray, weight: float) -> None:
        """Two rows for each point: how its x and its y on the map follow from place i."""
        (x, y), one, none = points.T, np.ones(len(points)), np.zeros(len(points))
        block = left[row : row + 2 * len(points), 4 * i : 4 * i + 4]
        block[0::2] = weight * np.stack([x, -y, one, none], axis=1)
        block[1::2] = weight * np.stack([y, x, none, one], axis=1)

    for i, j, a, b in shared:
        add(i, a, 1)
        add(j, b, -1)
        row += 2 * len(a)
    corners = np.array([[0, 0], [WIDTH, HEIGHT]], float)
    for i, place in enumerate(rough):
        add(i, corners, TRUST)
        right[row : row + 4] = lay(place, corners).ravel() * TRUST
        row += 4
    return np.linalg.lstsq(left, right, rcond=None)[0].reshape(-1, 4)


def misfit(pair: tuple, places: np.ndarray) -> float:
    """How many pixels the shared details of two pictures lie apart on the map."""
    i, j, a, b = pair
    return np.median(np.hypot(*(lay(places[i], a) - lay(places[j], b)).T))


def average_misfit(shared: list[tuple], places: np.ndarray) -> float:
    return np.mean([misfit(pair, places) for pair in shared])


def save(laid: list[tuple[np.ndarray, np.ndarray]]) -> None:
    pictures, shows = [], []
    for picture, (a, b, c, d) in laid[:: max(1, len(laid) // 80)]:
        turn = np.array([[a, -b, c], [b, a, d]])
        pictures.append(cv2.warpAffine(picture, turn, SIZE, flags=cv2.INTER_AREA))
        shows.append(cv2.warpAffine(usable(picture), turn, SIZE) > 200)
    pictures, shows = np.stack(pictures), np.stack(shows)
    result = np.zeros((*SIZE[::-1], 4), np.uint8)
    for row in range(len(result)):
        seen = shows[:, row].sum(axis=0) >= 3  # with less, a passing car would stay on the map
        layers = np.where(shows[:, row, seen, None], pictures[:, row, seen], np.nan)
        if seen.any():
            result[row, seen, :3] = np.nanmedian(layers, axis=0)
            result[row, seen, 3] = 255
    cv2.imwrite(str(FOLDER / "map.webp"), result, [cv2.IMWRITE_WEBP_QUALITY, 90])


def usable(picture: np.ndarray) -> np.ndarray:
    """White where the picture has something to show: not at its edge, and not pure black."""
    mask = np.zeros(picture.shape[:2], np.uint8)
    mask[EDGE:-EDGE, EDGE:-EDGE] = 255
    mask[picture.max(axis=2) < 6] = 0
    return mask


if __name__ == "__main__":
    main()
