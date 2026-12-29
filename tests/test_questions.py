"""Follow-up questions about the simulated patrol, with and without an AI model."""

from datetime import date, time

import pytest
from helpers import SETTINGS, at

from drone_agent.ai import AIUnavailable
from drone_agent.query import read_question
from drone_agent.questions import Analyst
from drone_agent.search import FrameSearch
from drone_agent.summary import summarise


class FakeGroq:
    """Gives prepared replies and remembers what it was asked."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.asked = []

    def ask(self, instructions, content, **options):
        self.asked.append(content)
        if not self.replies:
            raise AIUnavailable
        return self.replies.pop(0)

    ask_json = ask


@pytest.fixture
def analyst(patrol_store):
    return Analyst(SETTINGS, patrol_store, FrameSearch(patrol_store))


@pytest.fixture
def ask(analyst):
    return lambda question: analyst.ask(question).text


# --- exact answers ------------------------------------------------------------


def test_what_objects_were_in_the_video(ask):
    text = ask("What objects were in the video?")
    assert text.startswith("5 vehicles: white delivery van, silver sedan, blue Ford F150")
    assert "10 people" in text


def test_how_many_times_did_the_truck_enter(analyst):
    answer = analyst.ask("How many times did the blue Ford F150 enter today?")
    assert answer.text == "Blue Ford F150 entered 2 times: 22 Dec at 09:10 and 11:58."
    assert answer.frames == [24, 27]


def test_show_all_truck_events(ask):
    lines = ask("Show all truck events").splitlines()
    assert lines[0] == "6 events:"
    assert len(lines) == 7
    assert "- 22 Dec: Blue Ford F150 spotted at garage, 12:00." in lines


def test_who_was_there_at_midnight(ask):
    assert "Person in dark hoodie" in ask("Who was at the main gate at midnight?")


def test_counting_frames(ask):
    assert ask("How many frames were indexed?") == "44 frames, 21 Dec 08:00 to 22 Dec 22:48."
    assert ask("How many frames show the truck?").startswith("6 frames with a truck")


def test_a_question_about_the_drone_is_answered_from_its_telemetry(ask):
    assert ask("Where was the drone at 22:46?") == (
        "The drone was at the garage, 30 m high, battery at 20 to 24%."
    )
    at_the_end = "The drone was at the dock, 2 m high, battery at 14%."
    assert ask("What was the drone's battery at 22:48?") == at_the_end
    assert ask("Where is the drone now?") == at_the_end
    assert "2 to 40 m high" in ask("How high did the drone fly?")
    assert ask("Did the battery run low?").startswith("22 Dec: Drone battery at 19%, 22:46.")
    assert ask("What did the drone see at 22:46?").startswith("1 vehicle: Grey van")


def test_what_should_we_do(ask):
    assert "send a guard" in ask("What should we do about the grey van?").lower()


def test_one_alert_comes_with_its_reason(ask):
    assert "limit" in ask("Why was there a battery alert?")
    assert ask("What was the first alert?").startswith("22 Dec: Person loitering at main gate")


def test_what_changed(ask):
    assert "New: Blue Ford F150" in ask("What changed since yesterday?")


def test_things_that_were_not_there(ask):
    assert ask("Were there any buses?") == "I found no bus in the video."


def test_when_nobody_saw_it_arrive_the_answer_says_what_is_known(ask):
    text = ask("When did the grey van arrive at the garage?")
    assert text.startswith("The log has no grey van that entered the garage. It has this:")
    assert "Grey van spotted at garage, 22:45." in text


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "Which cars came in after 10 pm?",
            {"object": "car", "hours": (time(22), time(23, 59, 59))},
        ),
        (
            "Was a van here yesterday?",
            {"object": "van", "start": at("00:00:00", date(2026, 12, 21))},
        ),
        ("Who was there on 21 December?", {"end": at("23:59:59", date(2026, 12, 21))}),
        ("Alerts between 9 and 11:30", {"intent": "alerts", "hours": (time(9), time(11, 30))}),
        ("Show the high severity alerts", {"intent": "alerts", "severity": "high"}),
        ("When did the red car leave?", {"colour": "red", "kind": "left", "intent": "events"}),
        ("Where was the F150 last seen?", {"object": "Ford F150", "only": "last"}),
        ("Who wore the dark hoodie?", {"object": "dark hoodie"}),
    ],
)
def test_reading_a_question(question, expected):
    query, _ = read_question(question, SETTINGS, date(2026, 12, 22))
    assert {name: getattr(query, name) for name in expected} == expected


# --- open questions -----------------------------------------------------------


def test_half_understood_question_is_searched_not_guessed(analyst):
    """ "Break in" is not a known phrase, so listing every person would be a wrong answer."""
    assert analyst.ask("Did anyone try to break in?").query.intent == "search"


def test_without_ai_the_closest_frames_are_the_answer(analyst):
    answer = analyst.ask("Was there a delivery?")
    assert answer.text.startswith("The closest frames are:")
    assert set(answer.frames) == {3, 5, 6, 9, 10}  # the frames with the delivery van


def test_groq_answers_from_the_frames_and_facts_it_is_given(analyst):
    analyst.ai = FakeGroq("Yes, a white van came at 08:02 (frame 3).")
    answer = analyst.ask("Was there a delivery?")
    assert (answer.written_by, answer.frames) == ("Groq", [3])
    (given,) = analyst.ai.asked
    assert "Frame 3, 21 Dec 08:02, main gate: White delivery van entering" in given
    assert "White delivery van, seen 21 Dec 08:02 to 17:00, entered once" in given
    assert "Drone: 2 to 40 m high, battery at 14 to 98%" in given


def test_every_frame_that_groq_names_becomes_evidence(analyst):
    analyst.ai = FakeGroq("A white van came (frames 3, 5) and stayed (frames 6-9) until frame 10.")
    assert analyst.ask("Was there a delivery?").frames == [3, 5, 6, 7, 8, 9, 10]


@pytest.mark.parametrize(
    "text",
    [
        "It came at the gate (frame 3, 08:02) and left (frame 10, 21 Dec 17:00).",
        "Frames 3 (08:02) and 10 (17:00) show a white van.",
    ],
)
def test_times_and_dates_are_not_mistaken_for_frames(analyst, text):
    analyst.ai = FakeGroq(text)
    assert analyst.ask("Was there a delivery?").frames == [3, 10]


def test_groq_can_point_to_the_frame_of_a_log_line(analyst):
    analyst.ai = FakeGroq("The hatchback came first (frame 27).")
    answer = analyst.ask("Was there a delivery?")
    assert (answer.written_by, answer.frames) == ("Groq", [27])


@pytest.mark.parametrize("made_up", ["Yes, see frame 999.", "Yes, a van came at 03:33."])
def test_answer_with_a_made_up_frame_or_time_is_rejected(analyst, made_up):
    analyst.ai = FakeGroq(made_up)
    assert analyst.ask("Was there a delivery?").written_by == "index"


def test_groq_is_not_asked_when_the_index_can_answer(analyst):
    analyst.ai = FakeGroq()
    analyst.ask("Show all truck events")
    assert analyst.ai.asked == []


# --- the summary --------------------------------------------------------------


def test_summary_without_ai_names_the_worst_alerts(patrol_store):
    summary = summarise(patrol_store, "Maple Yard")
    assert summary.written_by == "index"
    assert summary.text.startswith("The drone saw 5 vehicles and 10 people at Maple Yard")
    assert "Person loitering at main gate, 00:01" in summary.text


def test_summary_by_groq_is_used_when_it_fits_the_facts(patrol_store):
    text = "A person in a dark hoodie loitered at the main gate at 00:01."
    assert summarise(patrol_store, "Maple Yard", FakeGroq(text)).text == text


@pytest.mark.parametrize(
    "bad", ["Someone broke in at 03:33.", "First sentence. Second sentence.", "word " * 80 + "."]
)
def test_summary_by_groq_is_dropped_when_it_does_not(patrol_store, bad):
    assert summarise(patrol_store, "Maple Yard", FakeGroq(bad)).written_by == "index"
