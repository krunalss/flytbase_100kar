"""Answers follow-up questions such as "What objects were in the video?".

There are two ways to an answer, and both name the frames behind it:

- Exact. When plain patterns understand every important word, the question becomes a search of
  the index. SQLite does the counting, so these answers need no AI and are always the same.
- By meaning. Any other question goes to the search by meaning. Groq then answers from the
  closest frames and the facts in the index. Without Groq, the closest frames are the answer.
"""

from __future__ import annotations

import re
from contextlib import suppress
from dataclasses import dataclass, field

from .ai import AIUnavailable, Groq
from .changes import compare
from .query import Query, read_question
from .search import FrameSearch
from .settings import Settings
from .store import Store
from .summary import collect_facts, summarise, times_are_known
from .wording import clock, count_of, day_of, join_words, names, period, times_in_words

LONGEST_LIST = 8
LONGEST_LOG = 40  # lines of the log that Groq gets

INSTRUCTIONS = """You answer a question about a drone patrol in one or two plain sentences, the way
you would say it to the owner of the property. Use only the facts and frames given. The alerts and
the log say what matters most. Copy times exactly as HH:MM. Put the numbers of the frames that show
it in brackets: (frame N) or (frames N and N). If the facts do not answer the question, only say
that the patrol does not show it, without any frame. Do not guess what people intend."""


@dataclass
class Answer:
    text: str
    frames: list[int] = field(default_factory=list)  # the evidence
    query: Query | None = None
    written_by: str = "index"  # or "Groq"


class Analyst:
    def __init__(
        self, settings: Settings, store: Store, search: FrameSearch, ai: Groq | None = None
    ):
        self.settings = settings
        self.store = store
        self.search = search
        self.ai = ai

    def ask(self, question: str) -> Answer:
        question = " ".join(question.split())[:300]
        days = self.store.days()
        if not question or not days:
            return Answer("Ask me about the patrol, such as: What objects were in the video?")
        query, understood = read_question(question, self.settings, days[-1])
        if not understood:
            query.intent = "search"
        answer = getattr(self, f"_{query.intent}")(query, question)
        answer.query = query
        answer.frames = sorted(set(answer.frames))
        return answer

    # --- exact answers --------------------------------------------------------

    def _objects(self, query: Query, question: str) -> Answer:
        found = self.store.objects(activity=query.activity, **query.filters)
        if not found:
            return Answer(f"I found no {_thing(query)}{_place_and_time(query)}.")
        vehicles = [item for item in found if item["kind"] == "vehicle"]
        people = [item for item in found if item["kind"] == "person"]
        sentences = []
        if vehicles:
            sentences.append(f"{count_of(len(vehicles), 'vehicle')}: {_names(vehicles)}.")
        if people:
            sentences.append(f"{count_of(len(people), 'person')}: {_names(people)}.")
        if len(people) > 1:
            minutes = self.settings.person_memory.seconds // 60
            sentences.append(f"Anyone who comes back after {minutes} minutes is counted again.")
        return Answer(" ".join(sentences), [id for item in found for id in item["frames"]])

    def _events(self, query: Query, question: str) -> Answer:
        events = self.store.events(kind=query.kind, **query.filters)
        if not events:
            action, where = f" that {query.kind}" if query.kind else "", _place_and_time(query)
            if query.kind in ("entered", "left"):  # "left the garage", not "left at the garage"
                where = where.replace(" at the ", " the ")
            text = f"The log has no {_thing(query)}{action}{where}."
            others = []
            if query.kind and (query.object or query.zone):  # seen, but not coming or going
                others = self.store.events(**query.filters)
            if others:
                text += f" It has this:\n{_list([_log_line(event) for event in others])}"
            return Answer(text, [event["frame_id"] for event in others])
        events = _pick(events, query)
        if query.kind == "passed":
            each = join_words([f"{it['label']} ({clock(it['time'])})" for it in events])
            text = f"{count_of(len(events), query.object or 'vehicle')} passed by: {each}."
        elif query.kind and not query.only:
            text = _count_events(events, query.kind)
        else:
            text = _list([_log_line(event) for event in events])
            if len(events) > 1:
                text = f"{count_of(len(events), 'event')}:\n{text}"
        return Answer(text, [event["frame_id"] for event in events])

    def _alerts(self, query: Query, question: str) -> Answer:
        alerts = self.store.alerts(rule=query.rule, severity=query.severity, **query.filters)
        if not alerts:
            return Answer(f"There were no such alerts{_place_and_time(query)}.")
        alerts = _pick(alerts, query)
        text = _list([_log_line(alert) for alert in alerts])
        if len(alerts) == 1:
            text += f" {alerts[0]['reason']} {alerts[0]['recommendation']}"
        else:
            text = f"{len(alerts)} alerts:\n{text}"
        return Answer(text, [id for alert in alerts for id in alert["frames"]])

    def _drone(self, query: Query, question: str) -> Answer:
        frames = self.store.frames(**query.filters)
        if not frames:
            return Answer(f"I found no frames{_place_and_time(query)}.")
        frames = _pick(frames, query)
        places = join_words([zone for zone in dict.fromkeys(it["zone"] for it in frames) if zone])
        text = f"The drone was at the {places}, {_flight(frames)}."
        return Answer(text, [frame["id"] for frame in frames])

    def _frames(self, query: Query, question: str) -> Answer:
        frames = self.store.frames(**query.filters)
        if not frames:
            return Answer(f"I found no frames with a {_thing(query)}{_place_and_time(query)}.")
        what = f" with a {_thing(query)}" if query.object or query.colour else ""
        when = period(frames[0]["time"], frames[-1]["time"])
        text = f"{count_of(len(frames), 'frame')}{what}, {when}."
        return Answer(text, [frame["id"] for frame in frames])

    def _changes(self, query: Query, question: str) -> Answer:
        day = query.start.date() if query.start else self.store.days()[-1]
        changes = compare(self.store, day)
        return Answer(changes.text, [id for item in changes.new for id in item["frames"]])

    def _summary(self, query: Query, question: str) -> Answer:
        between = {"start": query.start, "end": query.end}
        summary = summarise(self.store, self.settings.property_name, self.ai, **between)
        frames = [id for alert in self.store.alerts(**between) for id in alert["frames"]]
        return Answer(summary.text, frames, written_by=summary.written_by)

    # --- answers by meaning ---------------------------------------------------

    def _search(self, query: Query, question: str) -> Answer:
        # Only the place and time narrow the search. What to look for is a matter of meaning.
        where_and_when = {name: query.filters[name] for name in ("zone", "start", "end", "hours")}
        found = self.search.find(question, limit=LONGEST_LIST, **where_and_when)
        lines = {
            frame["id"]: f"Frame {frame['id']}, {day_of(frame['time'])} {clock(frame['time'])}, "
            f"{frame['zone']}: {frame['description']}"
            for frame in found
        }
        if self.ai:
            with suppress(AIUnavailable):
                return self._answer_with_ai(question, query, lines)
        if not found:
            return Answer("I found no frames about that.")
        closest = list(lines)[:5]
        return Answer(f"The closest frames are:\n{_list([lines[id] for id in closest])}", closest)

    def _answer_with_ai(self, question: str, query: Query, frames: dict[int, str]) -> Answer:
        facts = [collect_facts(self.store, self.settings.property_name)]
        facts += [f"Drone: {_flight(self.store.frames())}", "Log:"]
        log = self.store.events(start=query.start, end=query.end, hours=query.hours)[-LONGEST_LOG:]
        for event in log:
            facts.append(f"  {_log_line(event)} (frame {event['frame_id']})")
        some = ["", "The frames closest to the question:", *frames.values()]
        content = "\n".join([*facts, *some, "", f"Question: {question}"])
        text = self.ai.ask(INSTRUCTIONS, content)
        named = _frames_named(text)
        ends = {number for first_and_last in named for number in first_and_last}
        given = {*frames, *(event["frame_id"] for event in log)}
        if not ends <= given or not times_are_known(text, content):
            raise AIUnavailable("The answer mentions a frame or a time that it was not given")
        evidence = [number for first, last in named for number in range(first, last + 1)]
        return Answer(text, evidence, written_by="Groq")


def _frames_named(text: str) -> list[tuple[int, int]]:
    """[(1, 1), (3, 5)] for "frame 1, 09:18" and "frames 3-5, 22 Dec".

    Times and dates don't count."""
    text = re.sub(r"\(?\d+:\d\d\)?|\d+ [A-Z][a-z]{2}\b", "", text)
    lists = re.findall(r"\bframes? ((?:\d+|[ ,–-]|and)+)", text, re.IGNORECASE)
    parts = re.findall(r"(\d+)(?:[–-](\d+))?", " ".join(lists))
    return [(int(first), int(last or first)) for first, last in parts]


# --- wording ------------------------------------------------------------------


def _thing(query: Query) -> str:
    """What was looked for: "blue truck"."""
    return " ".join(filter(None, (query.colour, query.object))) or "person or vehicle"


def _place_and_time(query: Query) -> str:
    """Where and when: " at the garage on 22 Dec"."""
    text = f" at the {query.zone}" if query.zone else ""
    if query.start and query.end:
        if query.start.date() == query.end.date():
            text += f" on {day_of(query.start)}"
        else:
            text += f" from {period(query.start, query.end)}"
    if query.hours:
        text += f" between {query.hours[0]:%H:%M} and {query.hours[1]:%H:%M}"
    return text or " in the video"


def _flight(frames: list[dict]) -> str:
    """The height and the battery of the drone: "2 to 40 m high, battery at 14 to 98%"."""
    height = _range([round(it["altitude_m"]) for it in frames if it["altitude_m"] is not None])
    battery = _range([int(it["battery_pct"]) for it in frames if it["battery_pct"] is not None])
    return ", ".join(
        [
            f"{height} m high" if height else "height not recorded",
            f"battery at {battery}%" if battery else "battery level not recorded",
        ]
    )


def _range(values: list[int]) -> str:
    """ "2 to 40", or "8" when all are the same."""
    ends = [min(values), max(values)] if values else []
    return " to ".join(str(value) for value in dict.fromkeys(ends))


def _names(items: list[dict]) -> str:
    """Each name once. A short list also says when."""
    if len(items) > 2:
        return names(items)
    return join_words([f"{it['label']} ({period(it['first'], it['last'])})" for it in items])


def _count_events(events: list[dict], kind: str) -> str:
    """ "Blue Ford F150 entered 2 times: 22 Dec at 09:10 and 11:58."."""
    lines = []
    for card_id in dict.fromkeys(event["card_id"] for event in events):
        own = [event for event in events if event["card_id"] == card_id]
        days: dict[str, list[str]] = {}
        for event in own:
            days.setdefault(day_of(event["time"]), []).append(clock(event["time"]))
        when = "; ".join(f"{day} at {join_words(clocks)}" for day, clocks in days.items())
        lines.append(f"{own[0]['label']} {kind} {times_in_words(len(own))}: {when}.")
    return _list(lines)


def _pick(found: list[dict], query: Query) -> list[dict]:
    """Only the first or the last one, if the question asks for that."""
    return {"first": found[:1], "last": found[-1:]}.get(query.only, found)


def _log_line(event: dict) -> str:
    """ "22 Dec: Grey van spotted at garage, 22:45."."""
    return f"{day_of(event['time'])}: {event['text']}"


def _list(lines: list[str]) -> str:
    """One line as it is, several lines as a list."""
    if len(lines) == 1:
        return lines[0]
    shown = [f"- {line}" for line in lines[:LONGEST_LIST]]
    if len(lines) > LONGEST_LIST:
        shown.append(f"- and {len(lines) - LONGEST_LIST} more")
    return "\n".join(shown)
