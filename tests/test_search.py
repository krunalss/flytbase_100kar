"""Search by meaning. A small stand-in plays the part of the language model, except in the last
test, which measures the real one."""

import csv

import numpy as np
import pytest
from helpers import Watch

from drone_agent.search import FrameSearch, load_embedder
from drone_agent.settings import ROOT

# Each topic is one number in the vector, so words on the same topic point the same way.
TOPICS = ("climb break intruder", "van delivery parcel", "worker loading tools", "closed nobody")


def embed(sentences):
    counts = [
        [sum(word in sentence.lower() for word in topic.split()) + 0.01 for topic in TOPICS]
        for sentence in sentences
    ]
    vectors = np.array(counts, dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


@pytest.fixture
def store():
    watch = Watch().see(
        "08:00:00 main gate | Main gate closed, nobody around",
        "09:00:00 garage | White van parked",
        "09:05:00 garage | Worker loading tools",
        "23:00:00 back fence | Person climbing over the fence",
    )
    return watch.store


def test_finds_a_frame_that_shares_no_word_with_the_question(store):
    search = FrameSearch(store, embed)
    search.index_new_frames()
    best = search.find("was there an intruder?")[0]
    assert best["description"] == "Person climbing over the fence"
    assert best["score"] > 0.9


def test_filters_narrow_the_search(store):
    search = FrameSearch(store, embed)
    search.index_new_frames()
    assert {frame["zone"] for frame in search.find("intruder", zone="garage")} == {"garage"}


def test_equal_frames_stay_in_time_order():
    """Whatever the last digits are, which differ between Linux, Windows and Mac."""
    watch = Watch().see(*(f"{hour:02}:00:00 garage | White van parked" for hour in range(24)))
    noise = np.random.default_rng(1)
    search = FrameSearch(watch.store, lambda it: embed(it) + noise.normal(0, 1e-7, (len(it), 4)))
    search.index_new_frames()
    assert [frame["id"] for frame in search.find("a van", limit=24)] == list(range(1, 25))


def test_each_frame_is_indexed_once(store):
    search = FrameSearch(store, embed)
    assert search.index_new_frames() == 4
    assert search.index_new_frames() == 0


def test_without_a_model_it_matches_words(store):
    search = FrameSearch(store, embed=None)
    assert search.index_new_frames() == 0
    assert [frame["id"] for frame in search.find("who climbed over the fence?")] == [4]
    assert search.find("elephants") == []


def right_answers(search):
    """How many of 16 questions have a right frame among the first three results."""
    with open(ROOT / "data" / "simulated" / "search_questions.csv", encoding="utf-8") as file:
        questions = list(csv.DictReader(file))
    found = 0
    for row in questions:
        right = {int(number) for number in row["frames"].split()}
        found += any(frame["id"] in right for frame in search.find(row["question"], limit=3))
    return found


def test_meaning_beats_words_on_questions_in_other_words(patrol_store):
    pytest.importorskip("wordllama")
    by_meaning = FrameSearch(patrol_store, load_embedder())
    by_meaning.index_new_frames()
    assert right_answers(by_meaning) >= 13
    assert right_answers(FrameSearch(patrol_store)) <= 6
