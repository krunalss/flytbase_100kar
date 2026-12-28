"""The alert rules. Each alert says what happened, why it was raised, what the agent
remembers about it, and what to do next.

The rules read facts from memory and telemetry, never free text from an AI model, so the
same input always gives the same alerts.
"""

from __future__ import annotations

from datetime import datetime
from math import hypot

from .camera import GroundView
from .models import Alert, Card, Detection, Frame, Telemetry
from .settings import Settings
from .store import Store
from .wording import clock, join_words


class Rules:
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.ground = GroundView(settings) if settings.camera else None

    def check_sighting(
        self, card: Card, seen: Detection, frame: Frame, reading: Telemetry | None = None
    ) -> list[Alert]:
        """Run the security rules for one person or vehicle in one frame."""
        now, zone = frame.time, card.zone
        found = []
        if card.kind == "person" and seen.box and reading and self.ground:
            found.append(self._above_someone(card, seen, reading))
        if card.name not in self.settings.authorised:
            if card.kind == "person":
                found.append(self._perimeter(card, seen.activity, zone, now))
                found.append(self._loitering(card, zone, now))
            else:
                found.append(self._after_hours(card, zone, now))
                found.append(self._repeat_visitor(card, zone, now))
        return self._raise(found, now, frame.id)

    def check_drone(self, reading: Telemetry) -> list[Alert]:
        """Run the safety rules for the drone itself."""
        found = [self._battery(reading), self._altitude(reading), self._flying_area(reading)]
        return self._raise(found, reading.time)

    def _raise(
        self, found: list[Alert | None], now: datetime, frame_id: int | None = None
    ) -> list[Alert]:
        """Store new alerts. An incident that is still going on extends its alert instead."""
        new = []
        for alert in filter(None, found):
            quiet_since = now - self.settings.incident_gap
            if alert.rule == "repeat visitor":  # once a day is enough
                quiet_since = datetime.combine(now, datetime.min.time())
            frames = [frame_id] if frame_id is not None else []
            going_on = self.store.open_alert(alert.rule, alert.subject, quiet_since)
            if going_on:
                self.store.continue_alert(going_on["id"], now, going_on["frames"] + frames)
            else:
                alert.frames = frames
                new.append(self.store.add_alert(alert))
        return new

    # --- people ---------------------------------------------------------------

    def _loitering(self, card: Card, zone: str, now: datetime) -> Alert | None:
        stayed, night = now - card.zone_since, self.settings.is_night(now)
        place = self.settings.zone(zone)
        limit = self.settings.loiter if night else place and place.max_stay
        if not limit or stayed < limit:
            return None
        reason = f"{card.label} stayed at the {zone} for {stayed.seconds} seconds"
        if night:
            reason += f" during night hours ({self._night_hours()})."
            advice = f"Keep the drone on them and send a guard to the {zone}."
        else:
            reason += f". By day, {limit.seconds} seconds on foot is the limit there."
            advice = (
                "Take a closer look with the drone, and ask the staff if they know this person."
            )
        return Alert(
            time=now,
            rule="loitering",
            severity="high" if night else "medium",
            subject=card.id,
            text=f"Person loitering at {zone}, {now:%H:%M}.",
            reason=reason,
            context=self._person_history(card, zone, now),
            recommendation=advice,
            zone=zone,
            card_id=card.id,
        )

    def _perimeter(
        self, card: Card, activity: str | None, zone: str, now: datetime
    ) -> Alert | None:
        place = self.settings.zone(zone)
        if place is None or not place.restricted:
            return None
        doing = "climbing" if activity == "climbing" else "at"
        return Alert(
            time=now,
            rule="perimeter breach",
            severity="high",
            subject=card.id,
            text=f"Person {doing} {zone}, {now:%H:%M}.",
            reason=f"{card.label} is in a restricted zone, where nobody is allowed at any hour.",
            context=self._person_history(card, zone, now),
            recommendation=f"Send a guard to the {zone} now and follow the person with the drone. "
            "Call the police if they get inside.",
            zone=zone,
            card_id=card.id,
        )

    def _person_history(self, card: Card, zone: str, now: datetime) -> str:
        since = now - self.settings.person_memory
        earlier = self.store.alerts(card_id=card.id, start=since)
        if earlier:
            return f"Same person as an earlier alert: {earlier[-1]['text']}"
        before = self.store.last_other_zone(card.id, zone, since)
        if before:
            return f"The same person was at the {before['zone']} at {clock(before['time'])}."
        return f"First seen at {card.first_seen:%H:%M}. No earlier sightings."

    # --- vehicles -------------------------------------------------------------

    def _after_hours(self, card: Card, zone: str, now: datetime) -> Alert | None:
        if not self.settings.is_night(now) or zone not in self.settings.after_hours_zones:
            return None
        if card.first_seen == now:
            context = "This vehicle has never been seen here before."
        else:
            context = f"First seen on {card.first_seen:%d %b at %H:%M}."
        return Alert(
            time=now,
            rule="after-hours vehicle",
            severity="medium",
            subject=card.id,
            text=f"{card.label} at {zone} after hours, {now:%H:%M}.",
            reason=f"Vehicles are not expected at the {zone} during night hours "
            f"({self._night_hours()}).",
            context=context,
            recommendation="Check whether a late visit was booked. If not, send a guard to the "
            f"{zone} and note the number plate.",
            zone=zone,
            card_id=card.id,
        )

    def _repeat_visitor(self, card: Card, zone: str, now: datetime) -> Alert | None:
        visits = self.store.visits(card.id, day=now.date())
        entries = [visit["entered_at"] for visit in visits if visit["entry_seen"]]
        if len(entries) < self.settings.repeat_visits_per_day:
            return None
        times = join_words([clock(entry) for entry in entries])
        stays = [
            datetime.fromisoformat(visit["left_at"]) - datetime.fromisoformat(visit["entered_at"])
            for visit in visits
            if visit["left_at"]
        ]
        context = f"It entered at {times}."
        if stays:
            minutes = max(1, round(max(stays).seconds / 60))
            context += f" Its longest earlier stay was about {minutes} min."
        return Alert(
            time=now,
            rule="repeat visitor",
            severity="low",
            subject=card.id,
            text=f"{card.label} entered {len(entries)} times today, {now:%H:%M}.",
            reason=f"A vehicle that enters {self.settings.repeat_visits_per_day} or more times "
            "in a day is worth a look.",
            context=context,
            recommendation="Check the visitor list, or ask the driver why they keep coming back.",
            zone=zone,
            card_id=card.id,
        )

    # --- the drone itself -----------------------------------------------------

    def _battery(self, reading: Telemetry) -> Alert | None:
        limit = self.settings.min_battery_pct
        if reading.battery_pct is None or reading.battery_pct >= limit:
            return None
        recent = self.store.alerts(start=reading.time - self.settings.incident_gap)
        watching = [alert for alert in recent if alert["rule"] != "drone safety"]
        recommendation = "Bring the drone back to the dock now."
        if watching:
            recommendation += f" Send a guard to the {watching[-1]['zone']} to take over from it."
        return self._drone_alert(
            reading,
            subject="battery",
            text=f"Drone battery at {int(reading.battery_pct)}%, {reading.time:%H:%M}.",
            reason=f"The battery is below the {limit:.0f}% limit.",
            context=f"It is still covering an alert: {watching[-1]['text']}" if watching else "",
            recommendation=recommendation,
        )

    def _altitude(self, reading: Telemetry) -> Alert | None:
        limit = self.settings.max_altitude_m
        if reading.altitude_m <= limit:
            return None
        return self._drone_alert(
            reading,
            subject="altitude",
            text=f"Drone at {reading.altitude_m:.0f} m altitude, {reading.time:%H:%M}.",
            reason=f"The limit for this property is {limit:.0f} m.",
            recommendation=f"Descend below {limit:.0f} m.",
        )

    def _above_someone(self, card: Card, seen: Detection, reading: Telemetry) -> Alert | None:
        limit = self.settings.clear_of_people_m
        aside = hypot(*self.ground.from_drone(seen.box, reading))
        if aside >= limit:
            return None
        return self._drone_alert(
            reading,
            severity="medium",
            subject="above a person",
            text=f"Drone almost above a person, {reading.time:%H:%M}.",
            reason=f"{card.label} is only {aside:.1f} m to the side of the drone, which flies at "
            f"{reading.altitude_m:.0f} m. It should stay {limit:.0f} m clear of people.",
            recommendation="Move the drone to the side, away from the person.",
        )

    def _flying_area(self, reading: Telemetry) -> Alert | None:
        if self.settings.in_flying_area(*self.settings.on_map(reading.lat, reading.lon)):
            return None
        return self._drone_alert(
            reading,
            subject="flying area",
            text=f"Drone outside its flying area, {reading.time:%H:%M}.",
            reason="Its GPS position is outside the property boundary.",
            recommendation="Turn the drone back towards the dock.",
        )

    @staticmethod
    def _drone_alert(
        reading: Telemetry,
        subject: str,
        text: str,
        reason: str,
        recommendation: str,
        context: str = "",
        severity: str = "high",
    ) -> Alert:
        return Alert(
            time=reading.time,
            rule="drone safety",
            severity=severity,
            subject=subject,
            text=text,
            reason=reason,
            context=context,
            recommendation=recommendation,
        )

    def _night_hours(self) -> str:
        return f"{self.settings.night_start:%H:%M} to {self.settings.night_end:%H:%M}"
