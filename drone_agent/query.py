"""Turns a question into a search, with plain patterns and no AI.

The reader takes each part it understands out of the question: a place, a time, an object,
an action. If an important word is left over, the question was not fully understood, and the
caller searches by meaning instead of giving a half-right answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields
from datetime import date, datetime, time, timedelta

from . import parser
from .changes import whole_day
from .search import STOPWORDS
from .settings import Settings
from .wording import clock, day_of

# The alert rules, and the words people use for them.
RULES = {
    "loitering": r"loiter\w*",
    "perimeter breach": r"breach\w*|trespass\w*|intrusions?",
    "after-hours vehicle": r"after[- ]hours",
    "repeat visitor": r"repeat visitors?|keeps? coming back",
    "drone safety": r"drone safety(?: (?:issue|problem)s?)?|(?:fly|flew|flown|flying) safe(?:ly)?"
    r"|low (?:on )?battery|battery (?:\w+ )?low|battery (?=alert|warning)",
}
# What the telemetry tells: where the drone was, how high, and how full its battery was.
TELEMETRY = (
    r"where (?:is|was|did) the drone(?: go)?|drone's (?:position|location)"
    r"|(?:position|location) of the drone|how high|(?:(?:highest|lowest) )?(?:altitude|height)"
    r"|fly|flew|flown|flying|telemetry(?: (?:say|data))?"
    r"|(?:how much )?battery(?: (?:level|charge))?(?: (?:is|was))?(?: left)?"
)


@dataclass
class Query:
    """What to look for, where and when."""

    intent: str  # "objects", "events", "alerts", "drone", "frames", "changes", "summary", "search"
    object: str | None = None  # "truck", "person", "Ford F150", "dark hoodie"
    colour: str | None = None
    zone: str | None = None
    kind: str | None = None  # "entered", "left" or "passed"
    rule: str | None = None
    severity: str | None = None  # "high", "medium" or "low"
    activity: str | None = None  # "parked"
    start: datetime | None = None
    end: datetime | None = None
    hours: tuple[time, time] | None = None  # a time of day, on any day
    only: str | None = None  # the "first" or the "last" one

    @property
    def filters(self) -> dict:
        """The filters that every search in the store understands."""
        names = ("object", "colour", "zone", "start", "end", "hours")
        return {name: getattr(self, name) for name in names}

    def __str__(self) -> str:
        """ "events, object: truck, colour: blue"."""
        parts = [self.intent]
        for name in (field.name for field in fields(self)[1:]):
            value = getattr(self, name)
            if isinstance(value, datetime):
                parts.append(f"{name}: {day_of(value)} {clock(value)}")
            elif isinstance(value, tuple):
                parts.append(f"{name}: {value[0]:%H:%M} to {value[1]:%H:%M}")
            elif value:
                parts.append(f"{name}: {value}")
        return ", ".join(parts)


def read_question(question: str, settings: Settings, today: date) -> tuple[Query, bool]:
    """The question as a Query, and whether every important word was understood."""
    reader = _Reader(question)
    query = Query(intent="search")
    since_yesterday = reader.take(r"(?:since|from|than|to|with) (?:yesterday|the day before)")
    _read_time(reader, query, settings, today)
    for zone in settings.zones:  # before the objects, or a "car park" would be a car
        if query.zone is None and reader.take(parser.zone_words(zone)):
            query.zone = zone.name
    _read_object(reader, query)

    if reader.take(r"parked|parking"):
        query.activity = "parked"
    if reader.take(r"first|earliest"):
        query.only = "first"
    elif reader.take(r"latest|last|most recent|currently|now"):
        query.only = "last"
    changes = reader.take(
        r"chang\w+|differences?|what(?:'s| is| was) different|compared?|new|missing|gone"
    )
    summary = reader.take(
        r"summary|summari[sz]e|overview|recap|sum up|describe the video|what is the video about"
    )
    reader.take(r"in (?:one|a|a single|a few) (?:sentences?|words|lines?)|briefly|short")
    query.rule = next((rule for rule, words in RULES.items() if reader.take(words)), None)
    drone = False
    while reader.take(TELEMETRY):
        drone = True
    severity = r"(high|medium|low)(?:[- ](?:severity|risk|priority))? (?=alert)"
    if not query.rule and (match := reader.take(severity)):
        query.severity = match[1]
    alerts = reader.take(
        r"alerts?|alarms?|warnings?|incidents?|flagged|suspicious|unusual|strange|threats?"
        r"|what (?:should|can) (?:i|we) do|recommend\w*|advice"
    )
    if reader.take(r"enter\w*|entries|arriv\w+|c[ao]me in|visit(?:s|ed)?"):
        query.kind = "entered"
    elif reader.take(r"left|leaves?|leaving|exit\w*|depart\w*"):
        query.kind = "left"
    elif reader.take(r"(?:pass|passed|passing|passes|drove|driving|drives?)(?: (?:by|past))?"):
        query.kind = "passed"
    happened = reader.take(r"what(?: has)? happened|what went on|what(?:'s| is| was) going on")
    frames = reader.take(
        r"how many (?:frames|pictures|images|photos)|how long (?:is|was) the (?:video|footage)"
    )
    events = reader.take(r"events?|logs?|when|what time|where|history|timeline|activity")
    reader.take(r"appear(?:ed)?")
    objects = reader.take(
        r"how many(?: objects| things)?|objects?|things?|everything|frames?|footage|see|saw|seen"
    )

    something = query.object or query.colour or query.zone
    if changes or since_yesterday:
        query.intent = "changes"
    elif summary or (happened and not something and not query.hours):
        query.intent = "summary"
    elif alerts or query.rule:
        query.intent = "alerts"
    elif drone:
        query.intent = "drone"
    elif frames:
        query.intent = "frames"
    elif query.kind or events or happened or query.only:
        query.intent = "events"
    elif objects or something or query.start or query.hours or query.activity:
        query.intent = "objects"
    # The index has no exact answer to "What were they doing?", "What is parked now?" or "When did
    # the drone fly over the garage?".
    by_meaning = (
        re.search(r"\bdo(?:ing)?\W*$", question.lower())
        or (query.activity and query.only)
        or (query.intent == "drone" and (query.object or events))
    )
    understood = not reader.words_left() and not by_meaning
    return query, understood and query.intent != "search"


class _Reader:
    """Takes parts out of a question, so that we can see what is left."""

    FILLER = frozenset(
        "count day detected different drone drone's here indexed kind kinds log number patrol "
        "property raised recorded seen time times total track tracked type types video".split()
    )

    def __init__(self, question: str):
        self.text = question.lower()

    def take(self, pattern: str | re.Pattern) -> re.Match | None:
        if isinstance(pattern, str):
            pattern = rf"\b(?:{pattern})\b"
        match = re.search(pattern, self.text)
        if match:
            self.text = f"{self.text[: match.start()]} , {self.text[match.end() :]}"
        return match

    def words_left(self) -> list[str]:
        words = re.findall(r"[a-z0-9][\w'-]*", self.text)
        return [word for word in words if word not in STOPWORDS | self.FILLER]


_CLOTHES = rf"(?:(?:dark|light|{parser.COLOURS}) ){{0,2}}(?:{parser.GARMENTS})"
_ANYONE = r"anyone|anybody|someone|somebody|who|nobody|no one"


def _read_object(reader: _Reader, query: Query) -> None:
    clothes = reader.take(rf"(?:(?:in|wearing) )?(?:an? |the )?({_CLOTHES})")
    match = reader.take(parser.OBJECT)
    colour = reader.take(parser.COLOUR)
    if colour:
        query.colour = colour[1].replace("gray", "grey")
    if clothes:
        query.object = clothes[1]
    elif match and match["model"]:
        query.object = parser.MODELS[match["model"]][0]
    elif match and match["vehicle"]:
        query.object = parser.singular(match["vehicle"], parser.VEHICLES)
    elif match:
        query.object = parser.PEOPLE[parser.singular(match["person"], parser.PEOPLE)]
    elif reader.take(_ANYONE):
        query.object = "person"


_CLOCK = r"(\d{1,2})(?::(\d{2}))?(?::\d{2})?\s*(am|pm)?"
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _read_time(reader: _Reader, query: Query, settings: Settings, today: date) -> None:
    dusk, dawn = settings.night_start, settings.night_end
    one_day = timedelta(days=1)
    if reader.take(r"last night|overnight"):
        query.start = datetime.combine(today - one_day, dusk)
        query.end = datetime.combine(today, dawn)
    elif reader.take(r"tonight"):
        query.start = datetime.combine(today, dusk)
        query.end = datetime.combine(today + one_day, dawn)
    elif day := _read_day(reader, today):
        query.start, query.end = whole_day(day).values()

    for words, hours in {
        r"(?:at )?midnight": (time(23, 45), time(0, 15)),
        r"(?:at )?(?:noon|midday)": (time(11, 45), time(12, 15)),
        r"(?:at )?night": (dusk, dawn),
        r"(?:in the |this )?morning": (time(5), time(12)),
        r"(?:in the |this )?afternoon": (time(12), time(17)),
        r"(?:in the |this )?evening": (time(17), time(22)),
    }.items():
        if reader.take(words):
            query.hours = hours
            return
    if match := reader.take(rf"(?:between|from) {_CLOCK} (?:and|to|until) {_CLOCK}"):
        query.hours = (_time_of_day(match.groups()[:3]), _time_of_day(match.groups()[3:]))
    elif match := reader.take(rf"(?:after|since|from) {_CLOCK}"):
        query.hours = (_time_of_day(match.groups()), time(23, 59, 59))
    elif match := reader.take(rf"(?:before|until|till) {_CLOCK}"):
        query.hours = (time.min, _time_of_day(match.groups()))
    elif match := reader.take(rf"(?:at|around|about) {_CLOCK}"):
        moment = datetime.combine(today, _time_of_day(match.groups()))
        margin = timedelta(minutes=1 if match[2] else 5)  # "at 09:20" is more exact than "at 9"
        query.hours = ((moment - margin).time(), (moment + margin).time())


def _read_day(reader: _Reader, today: date) -> date | None:
    if reader.take(r"today|this day"):
        return today
    if reader.take(r"yesterday|the day before"):
        return today - timedelta(days=1)
    month = rf"(?P<month>{'|'.join(_MONTHS)})[a-z]*"
    number = r"(?P<number>\d{1,2})(?:st|nd|rd|th)?"
    match = reader.take(rf"(?:on )?(?:the )?{number} (?:of )?{month}")
    match = match or reader.take(rf"(?:on )?{month} {number}")
    if match is None:
        return None
    try:
        return date(today.year, _MONTHS.index(match["month"]) + 1, int(match["number"]))
    except ValueError:  # such as 31 February
        return None


def _time_of_day(parts: tuple[str | None, ...]) -> time:
    hour, minute, half = int(parts[0]), int(parts[1] or 0), parts[2]
    if half:
        hour = hour % 12 + (12 if half == "pm" else 0)
    return time(min(hour, 23), min(minute, 59))
