"""The SQLite index: every frame, sighting, visit, event and alert, searchable by time or object."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import fields
from datetime import date, datetime, time
from pathlib import Path

from .models import Alert, Card, Detection, Event, Frame, Telemetry

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
    time TEXT PRIMARY KEY, lat REAL, lon REAL, altitude_m REAL, battery_pct REAL, heading REAL,
    zone TEXT);

-- One row per video frame, with where the drone was at that moment.
CREATE TABLE IF NOT EXISTS frames (
    id INTEGER PRIMARY KEY, time TEXT NOT NULL, zone TEXT, description TEXT, described_by TEXT,
    image TEXT, lat REAL, lon REAL, altitude_m REAL, battery_pct REAL, heading REAL);
CREATE INDEX IF NOT EXISTS frames_by_time ON frames(time);

-- Two ways to search what frames say: by their words, and by their meaning.
CREATE VIRTUAL TABLE IF NOT EXISTS frame_words USING fts5(words, tokenize = 'porter');
CREATE TABLE IF NOT EXISTS frame_vectors (frame_id INTEGER PRIMARY KEY, vector BLOB NOT NULL);

-- Property memory: one card per person or vehicle.
CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY, kind TEXT, type TEXT, name TEXT, colour TEXT, model TEXT, clothing TEXT,
    first_seen TEXT, last_seen TEXT, zone TEXT, zone_since TEXT, on_site INTEGER,
    sightings INTEGER, track INTEGER, spot TEXT, label TEXT);

-- One row per object per frame.
CREATE TABLE IF NOT EXISTS sightings (
    frame_id INTEGER, card_id TEXT, time TEXT, zone TEXT, activity TEXT,
    matched_on TEXT, confidence REAL, box TEXT, spot TEXT);
CREATE INDEX IF NOT EXISTS sightings_by_card ON sightings(card_id, time);
CREATE INDEX IF NOT EXISTS sightings_by_frame ON sightings(frame_id);

-- entry_seen is 0 when something was already inside the first time we saw it.
CREATE TABLE IF NOT EXISTS visits (
    card_id TEXT, entered_at TEXT, left_at TEXT, entry_seen INTEGER);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, time TEXT, kind TEXT, zone TEXT, card_id TEXT, text TEXT,
    frame_id INTEGER);
CREATE INDEX IF NOT EXISTS events_by_time ON events(time);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY, time TEXT, last_time TEXT, rule TEXT, severity TEXT, subject TEXT,
    zone TEXT, card_id TEXT, text TEXT, reason TEXT, context TEXT, recommendation TEXT,
    frames TEXT);
CREATE INDEX IF NOT EXISTS alerts_by_subject ON alerts(rule, subject, last_time);
"""


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        # The visitors of the dashboard share this connection, and take turns with the lock.
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def copy(self) -> Store:
        """A copy in memory, for trying things out without changing this one."""
        other = Store()
        with self.lock:
            self.db.backup(other.db)
        return other

    # --- writing --------------------------------------------------------------

    def add_telemetry(self, reading: Telemetry, zone: str | None) -> None:
        self._insert("telemetry", _text(reading.time), *_position(reading), zone)

    def add_frame(self, frame: Frame, zone: str, reading: Telemetry | None) -> None:
        described = (zone, frame.description, frame.described_by, frame.image)
        self._insert("frames", frame.id, _text(frame.time), *described, *_position(reading))

    def add_sighting(
        self, frame: Frame, card: Card, seen: Detection, zone: str, matched_on: str
    ) -> None:
        details = (seen.activity, matched_on, seen.confidence, _text(seen.box), _text(seen.spot))
        self._insert("sightings", frame.id, card.id, _text(frame.time), zone, *details)

    def add_words(self, frame_id: int, words: str) -> None:
        self.db.execute("INSERT INTO frame_words(rowid, words) VALUES (?, ?)", (frame_id, words))

    def add_vector(self, frame_id: int, vector: bytes) -> None:
        self._insert("frame_vectors", frame_id, vector)

    def save_card(self, card: Card) -> None:
        self._insert("cards", *(_text(value) for value in vars(card).values()), card.label)

    def start_visit(self, card_id: str, moment: datetime, entry_seen: bool) -> None:
        self._insert("visits", card_id, _text(moment), None, entry_seen)

    def end_visit(self, card_id: str, moment: datetime) -> None:
        self.db.execute(
            "UPDATE visits SET left_at = ? WHERE card_id = ? AND left_at IS NULL",
            (_text(moment), card_id),
        )

    def add_event(self, event: Event) -> Event:
        details = (event.kind, event.zone, event.card_id, event.text, event.frame_id)
        event.id = self._insert("events", None, _text(event.time), *details)
        return event

    def add_alert(self, alert: Alert) -> Alert:
        alert.last_time = alert.last_time or alert.time
        values = {name: _text(value) for name, value in vars(alert).items() if name != "id"}
        values["frames"] = json.dumps(alert.frames)
        columns, marks = ", ".join(values), ", ".join(f":{name}" for name in values)
        sql = f"INSERT INTO alerts({columns}) VALUES ({marks})"
        alert.id = self.db.execute(sql, values).lastrowid
        return alert

    def continue_alert(self, alert_id: int, moment: datetime, frames: list[int]) -> None:
        """The same incident is still going on: extend its alert instead of raising a new one."""
        self.db.execute(
            "UPDATE alerts SET last_time = ?, frames = ? WHERE id = ?",
            (_text(moment), json.dumps(frames), alert_id),
        )

    def commit(self) -> None:
        self.db.commit()

    # --- searching ------------------------------------------------------------
    # These methods share one set of filters. All are optional, and they combine:
    #   start, end   from one moment to another
    #   hours        a time of day, such as (22:00, 05:00), on any day
    #   zone         "main gate"
    #   object       a kind ("person"), a type ("truck") or part of a label ("ford f150")
    #   colour       "blue"
    # Any other name must match its column exactly, such as kind="entered".

    def frames(self, *, ids: list[int] | None = None, **filters) -> list[dict]:
        """Frames in time order, each with the objects seen in it."""
        where = _which_frames(**filters)
        if ids is not None:
            where.add(f"f.id IN ({', '.join('?' * len(ids))})", *ids)
        rows = self._rows(f"SELECT f.* FROM frames f {where.sql} ORDER BY f.time, f.id", where)
        for row in rows:
            row["objects"] = self.objects_in(row["id"])
        return rows

    def frame_ids(self, **filters) -> set[int]:
        """Only the numbers of the frames that fit, which is quick for a long video too."""
        where = _which_frames(**filters)
        return {row["id"] for row in self._rows(f"SELECT f.id FROM frames f {where.sql}", where)}

    def objects_in(self, frame_id: int) -> list[dict]:
        """Every person and vehicle in one frame."""
        rows = self._rows(
            "SELECT s.card_id, c.label, c.kind, c.type, s.zone, s.activity, s.matched_on,"
            f" s.confidence, s.box, s.spot FROM {_SIGHTINGS} WHERE s.frame_id = ? ORDER BY s.rowid",
            [frame_id],
        )
        for row in rows:
            for name in ("box", "spot"):
                row[name] = json.loads(row[name]) if row[name] else None
        return rows

    def objects(self, **filters) -> list[dict]:
        """Every person and vehicle that fits, with when it was seen and in which frames."""
        where = _Where("s", **filters)
        rows = self._rows(
            "SELECT c.id, c.label, c.kind, c.type, MIN(s.time) AS first, MAX(s.time) AS last,"
            f" json_group_array(s.frame_id) AS frames FROM {_SIGHTINGS} {where.sql}"
            " GROUP BY c.id ORDER BY MIN(s.rowid)",
            where,
        )
        return _with_frame_list(rows)

    def events(self, **filters) -> list[dict]:
        """The log in time order. Every truck event is events(object="truck")."""
        where = _Where("e", **filters)
        return self._rows(
            "SELECT e.*, c.label, c.type FROM events e JOIN cards c ON c.id = e.card_id"
            f" {where.sql} ORDER BY e.time, e.id",
            where,
        )

    def alerts(self, **filters) -> list[dict]:
        where = _Where("a", **filters)
        rows = self._rows(
            "SELECT a.* FROM alerts a LEFT JOIN cards c ON c.id = a.card_id"
            f" {where.sql} ORDER BY a.time, a.id",
            where,
        )
        return _with_frame_list(rows)

    def open_alert(self, rule: str, subject: str, since: datetime) -> dict | None:
        """The latest alert for this rule and subject, if it was still going on after `since`."""
        rows = self._rows(
            "SELECT * FROM alerts WHERE rule = ? AND subject = ? AND last_time >= ?"
            " ORDER BY id DESC LIMIT 1",
            [rule, subject, _text(since)],
        )
        return _with_frame_list(rows)[0] if rows else None

    def telemetry(self) -> list[dict]:
        return self._rows("SELECT * FROM telemetry ORDER BY time")

    def rank_by_words(self, words: list[str]) -> list[int]:
        """Frame ids that contain any of these words, best match first."""
        query = " OR ".join(f'"{word}"' for word in words)
        sql = "SELECT rowid FROM frame_words WHERE frame_words MATCH ? ORDER BY rank"
        return [row["rowid"] for row in self._rows(sql, [query])] if words else []

    def vectors(self) -> list[tuple[int, bytes]]:
        rows = self._rows("SELECT frame_id, vector FROM frame_vectors")
        return [(row["frame_id"], row["vector"]) for row in rows]

    def frames_without_vector(self) -> list[tuple[int, str]]:
        """The number and the description of each frame that is new to the search by meaning."""
        rows = self._rows(
            "SELECT id, description FROM frames"
            " WHERE id NOT IN (SELECT frame_id FROM frame_vectors)"
        )
        return [(row["id"], row["description"]) for row in rows]

    # --- property memory ------------------------------------------------------

    def cards(self, **filters) -> list[dict]:
        """History cards, oldest first, each with the zones it was seen in and its visits."""
        where = _Where("c", **filters)
        rows = self._rows(f"SELECT c.* FROM cards c {where.sql} ORDER BY c.first_seen, c.id", where)
        for row in rows:
            zones = self._rows(
                "SELECT zone FROM sightings WHERE card_id = ? GROUP BY zone ORDER BY MIN(rowid)",
                [row["id"]],
            )
            row["zones"] = [zone["zone"] for zone in zones]
            row["visits"] = self.visits(row["id"])
        return rows

    def visits(self, card_id: str, day: date | None = None) -> list[dict]:
        where = _Where("v", card_id=card_id)
        if day:
            where.add("date(v.entered_at) = ?", _text(day))
        return self._rows(f"SELECT v.* FROM visits v {where.sql} ORDER BY v.entered_at", where)

    def sighting_before(self, card_id: str, frame_id: int) -> dict | None:
        """The last time this person or vehicle was seen before the given frame, and the first."""
        rows = self._rows(
            "SELECT s.zone, s.time, c.first_seen AS first FROM sightings s"
            " JOIN cards c ON c.id = s.card_id WHERE s.card_id = ? AND s.frame_id < ?"
            " ORDER BY s.frame_id DESC LIMIT 1",
            [card_id, frame_id],
        )
        return rows[0] if rows else None

    def last_other_zone(self, card_id: str, zone: str, since: datetime) -> dict | None:
        """Where else this person or vehicle was seen since then: its latest zone and time."""
        rows = self._rows(
            "SELECT zone, time FROM sightings WHERE card_id = ? AND zone != ? AND time >= ?"
            " ORDER BY time DESC LIMIT 1",
            [card_id, zone, _text(since)],
        )
        return rows[0] if rows else None

    def load_cards(self) -> dict[str, Card]:
        cards = {}
        for row in self._rows("SELECT * FROM cards ORDER BY first_seen, id"):
            values = {field.name: row[field.name] for field in fields(Card)}
            for name in ("first_seen", "last_seen", "zone_since"):
                values[name] = datetime.fromisoformat(values[name])
            values["on_site"] = bool(values["on_site"])
            values["spot"] = tuple(json.loads(values["spot"])) if values["spot"] else None
            cards[row["id"]] = Card(**values)
        return cards

    def days(self) -> list[date]:
        rows = self._rows("SELECT DISTINCT date(time) AS day FROM frames ORDER BY day")
        return [date.fromisoformat(row["day"]) for row in rows]

    # --- helpers --------------------------------------------------------------

    def _insert(self, table: str, *values) -> int:
        marks = ", ".join("?" * len(values))
        return self.db.execute(f"INSERT OR REPLACE INTO {table} VALUES ({marks})", values).lastrowid

    def _rows(self, sql: str, values: list | _Where = ()) -> list[dict]:
        values = values.values if isinstance(values, _Where) else values
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, values)]


_SIGHTINGS = "sightings s JOIN cards c ON c.id = s.card_id"


class _Where:
    """Builds the WHERE part of a query from the filters that were given."""

    def __init__(
        self,
        table: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        hours: tuple[time, time] | None = None,
        zone: str | None = None,
        object: str | None = None,
        colour: str | None = None,
        **columns,
    ):
        self.conditions: list[str] = []
        self.values: list = []
        if start:
            self.add(f"{table}.time >= ?", _text(start))
        if end:
            self.add(f"{table}.time <= ?", _text(end))
        if hours:
            joined = "AND" if hours[0] <= hours[1] else "OR"  # OR when it runs past midnight
            self.add(
                f"(time({table}.time) >= ? {joined} time({table}.time) <= ?)",
                *(f"{hour:%H:%M:%S}" for hour in hours),
            )
        if zone:
            self.add(f"{table}.zone = ?", zone)
        if object:
            name = object.strip().lower()
            self.add("(c.kind = ? OR c.type = ? OR c.label LIKE ?)", name, name, f"%{name}%")
        if colour:
            self.add("c.colour LIKE ?", f"%{colour.strip().lower()}%")
        for column, value in columns.items():
            if value is not None:
                self.add(f"{table}.{column} = ?", value)

    def add(self, condition: str, *values) -> None:
        self.conditions.append(condition)
        self.values += values

    @property
    def sql(self) -> str:
        return f"WHERE {' AND '.join(self.conditions)}" if self.conditions else ""


def _which_frames(words: str | None = None, **filters) -> _Where:
    """The filters for frames. An object or a colour is a matter of what was seen in them."""
    if filters.get("object") or filters.get("colour"):
        seen = _Where("s", **filters)
        where = _Where("f")
        where.add(f"f.id IN (SELECT s.frame_id FROM {_SIGHTINGS} {seen.sql})", *seen.values)
    else:
        where = _Where("f", **filters)
    if words:
        quoted = " ".join(f'"{word}"' for word in words.replace('"', " ").split())
        where.add("f.id IN (SELECT rowid FROM frame_words WHERE frame_words MATCH ?)", quoted)
    return where


def _with_frame_list(rows: list[dict]) -> list[dict]:
    for row in rows:
        row["frames"] = json.loads(row["frames"])
    return rows


def _position(reading: Telemetry | None) -> tuple:
    if reading is None:
        return (None,) * 5
    return reading.lat, reading.lon, reading.altitude_m, reading.battery_pct, reading.heading


def _text(value):
    """Times are stored as "2026-12-22T00:01:00", which also sorts correctly as text."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, tuple):
        return json.dumps(value)
    return value.isoformat() if isinstance(value, date) else value
