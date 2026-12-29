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
from collections.abc import Callable, Iterator
from itertools import islice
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
        self.ids: list[int] = []  # the frame that each row of the matrix is about
        self.matrix = np.empty((0, 0), np.float32)

    def index_new_frames(self) -> int:
        """Store a vector for every frame that has none yet. Returns how many were added."""
        if self.embed is None:
            return 0
        new = self.store.frames_without_vector()
        if new:
            vectors = self.embed([description for _, description in new])
            for (frame_id, _), vector in zip(new, vectors):
                self.store.add_vector(frame_id, np.asarray(vector, np.float32).tobytes())
            self.store.commit()
        if stored := self.store.vectors():
            self.ids = [frame_id for frame_id, _ in stored]
            together = b"".join(vector for _, vector in stored)
            self.matrix = np.frombuffer(together, np.float32).reshape(len(stored), -1)
        return len(new)

    def find(self, text: str, limit: int = 5, **filters) -> list[dict]:
        """The frames closest in meaning, best first. Filters narrow it, such as zone="garage"."""
        fits = self.store.frame_ids(**filters)
        best = dict(islice(((id, score) for id, score in self._rank(text) if id in fits), limit))
        frames = {frame["id"]: frame for frame in self.store.frames(ids=list(best))}
        return [frames[id] | {"score": score} for id, score in best.items()]

    def _rank(self, text: str) -> Iterator[tuple[int, float | None]]:
        if not self.ids:
            words = [w for w in re.findall(r"\w+", text.lower()) if w not in STOPWORDS]
            return ((frame_id, None) for frame_id in self.store.rank_by_words(words))
        # Every vector has length 1, so the dot product is the cosine of the angle between them.
        # The last digits differ between computers. Rounded, equal frames stay in time order.
        scores = np.round(self.matrix @ np.asarray(self.embed([text])[0], np.float32), 4)
        return ((self.ids[i], float(scores[i])) for i in np.argsort(-scores, kind="stable"))
