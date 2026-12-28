"""Search by meaning: finds frames about the same thing, even when the words differ.

A small language model turns each frame's sentence into a vector of 256 numbers. Sentences
with a similar meaning get vectors that point the same way, so "someone breaking in" lands
close to "person climbing over the back fence".

The model is WordLlama. It comes inside its Python package (16 MB), so it needs no download,
GPU or key. SQLite stores the vectors next to the frames, and numpy compares them all in one
step, so there is no separate vector database to run. Without the package, the search falls
back to matching words.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .store import Store

Embedder = Callable[[list[str]], np.ndarray]  # sentences in, one vector of length 1 per row out

# Words too common to say anything about a frame.
STOPWORDS = frozenset(
    "a about all am an and any are as at be been being but by can could did do does during "
    "every find for from get give go got had has have he her him his how i if in into is it its "
    "just list look me my near no not of on one or our out over please see seen she should show "
    "some tell than that the their them then there these they this those through to up us was we "
    "were what when where which while who whom whose why will with would you your".split()
)


def load_embedder() -> Embedder | None:
    """The sentence model, or None when its package is not installed."""
    try:
        import wordllama
    except ImportError:
        return None
    package = Path(wordllama.__file__).parent
    model = wordllama.WordLlama.load(cache_dir=package, disable_download=True)
    return lambda sentences: model.embed(sentences, norm=True)


class FrameSearch:
    def __init__(self, store: Store, embed: Embedder | None = None):
        self.store = store
        self.embed = embed

    def index_new_frames(self) -> int:
        """Store a vector for every frame that has none yet. Returns how many were added."""
        done = {frame_id for frame_id, _ in self.store.vectors()}
        frames = [frame for frame in self.store.frames() if frame["id"] not in done]
        if not frames or self.embed is None:
            return 0
        vectors = self.embed([frame["description"] for frame in frames])
        for frame, vector in zip(frames, vectors):
            self.store.add_vector(frame["id"], np.asarray(vector, np.float32).tobytes())
        self.store.commit()
        return len(frames)

    def find(self, text: str, limit: int = 5, **filters) -> list[dict]:
        """The frames closest in meaning, best first. Filters narrow it, such as zone="garage"."""
        frames = {frame["id"]: frame for frame in self.store.frames(**filters)}
        ranked = [(id, score) for id, score in self._rank(text) if id in frames]
        return [frames[id] | {"score": score} for id, score in ranked[:limit]]

    def _rank(self, text: str) -> list[tuple[int, float | None]]:
        stored = self.store.vectors() if self.embed else []
        if not stored:
            words = [w for w in re.findall(r"\w+", text.lower()) if w not in STOPWORDS]
            return [(frame_id, None) for frame_id in self.store.rank_by_words(words)]
        ids, blobs = zip(*stored)
        matrix = np.frombuffer(b"".join(blobs), np.float32).reshape(len(ids), -1)
        # Every vector has length 1, so the dot product is the cosine of the angle between them.
        scores = matrix @ np.asarray(self.embed([text])[0], np.float32)
        return [(ids[i], float(scores[i])) for i in np.argsort(-scores, kind="stable")]
