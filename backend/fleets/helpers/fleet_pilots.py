"""Everyone on a fleet, one row per player: who is coming and with what,
and, for who manages its invites, who hasn't answered and who is out.
See docs/fleets/private-fleets.md, "Pilots tab"."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from django.utils import timezone

from eveonline.helpers.characters.identity import primary_characters_for_users
from eveonline.models import EveCharacter, EveCorporation
from fleets.helpers.composition import dropped_by_variant
from fleets.helpers.invite_chance import (
    CHANCES,
    SILENCE,
    fleets_flown,
    group_from,
    silence_weight,
)
from fleets.helpers.private_fleets import (
    reping_at,
    seats_by_hull,
    target_progress,
)
from fleets.models import (
    EveFleet,
    EveFleetComing,
    EveFleetInvite,
    EveFleetRemoval,
    EveFleetRoleVolunteer,
    EveFleetShipVolunteer,
)

COMING = "coming"
PENDING = "pending"
OUT = "out"
REMOVED = "removed"
EXPIRED = "expired"


def _ships(fleet: EveFleet, volunteers) -> dict[int, list[dict]]:
    """Character -> the ships it signed up, with the seat each fills."""
    volunteers = list(volunteers)
    hulls = {v.target_ship_id for v in volunteers if v.target_ship_id}
    seats = seats_by_hull(fleet, hulls)
    dropped = dropped_by_variant(fleet)
    ships: dict[int, list[dict]] = defaultdict(list)
    for volunteer in volunteers:
        seat = seats.get(volunteer.target_ship_id)
        ships[volunteer.character_id].append(
            {
                "volunteer_id": volunteer.id,
                "character_id": volunteer.character_id,
                "character_name": volunteer.character_name,
                "ship_type_id": volunteer.target_ship_id or 0,
                "name": volunteer.target_name,
                "seat_id": seat.id if seat else None,
                "pick_again": volunteer.fitting_id in dropped,
            }
        )
    return ships


def _status(user_id, invite, removed: set[int], has_ship: bool) -> str:
    if user_id in removed:
        return REMOVED
    if has_ship or invite is None:
        return COMING
    if invite.expired_at:
        return EXPIRED
    return {
        EveFleetInvite.ANSWER_IN: COMING,
        EveFleetInvite.ANSWER_OUT: OUT,
    }.get(invite.answer, PENDING)


def _invite_fields(fleet, invite, seats, leak_trace: bool) -> dict:
    seat = seats.get(invite.ship_type_id)
    return {
        "invite_id": invite.id,
        "asked_ship_type_id": invite.ship_type_id,
        "asked_seat_id": seat.id if seat else None,
        "source_kind": invite.source_kind,
        "source_name": seat.name if seat else invite.source_name,
        "confidence": invite.confidence,
        "invited_at": invite.sent_at or invite.created_at,
        "opened_at": invite.first_viewed_at if leak_trace else None,
        "answered_at": (
            invite.answered_at
            if invite.answer != EveFleetInvite.ANSWER_PENDING
            else None
        ),
        "dm_delivered": invite.dm_delivered,
        "reping_at": reping_at(fleet, invite),
    }


def fleet_pilots(fleet: EveFleet, *, leak_trace: bool = False) -> list[dict]:
    """Every pilot, for who manages the invites: ``seen_by_pilot`` is what
    anyone else gets. ``leak_trace``: with when each opened the fleet."""
    ships = _ships(
        fleet,
        EveFleetShipVolunteer.objects.filter(eve_fleet=fleet)
        .select_related("fitting", "fleet_fitting")
        .order_by("id"),
    )
    owners = dict(
        EveCharacter.objects.filter(
            character_id__in=list(ships), user_id__isnull=False
        ).values_list("character_id", "user_id")
    )
    ships_of: dict[int, list[dict]] = defaultdict(list)
    strangers = []
    for character_id, rows in ships.items():
        if character_id in owners:
            ships_of[owners[character_id]] += rows
        else:
            # A character nobody owns any more still flies its ship.
            strangers.append(rows)
    invites = {
        invite.user_id: invite
        for invite in EveFleetInvite.objects.filter(eve_fleet=fleet)
    }
    removed = set(
        EveFleetRemoval.objects.filter(eve_fleet=fleet).values_list(
            "user_id", flat=True
        )
    )
    coming = set(
        EveFleetComing.objects.filter(eve_fleet=fleet).values_list(
            "user_id", flat=True
        )
    )
    # A role is coming too, unless the pilot has said they're out since.
    coming |= {
        user_id
        for user_id in EveCharacter.objects.filter(
            character_id__in=EveFleetRoleVolunteer.objects.filter(
                eve_fleet=fleet
            ).values("character_id"),
            user_id__isnull=False,
        ).values_list("user_id", flat=True)
        if user_id not in invites
        or invites[user_id].answer != EveFleetInvite.ANSWER_OUT
    }
    user_ids = {*ships_of, *coming, *invites, *removed}
    mains = primary_characters_for_users(user_ids)
    corporations = dict(
        EveCorporation.objects.filter(
            corporation_id__in={
                main.corporation_id
                for main in mains.values()
                if main.corporation_id
            }
        ).values_list("corporation_id", "name")
    )
    seats = seats_by_hull(fleet, {i.ship_type_id for i in invites.values()})
    pilots = []
    for user_id in user_ids:
        invite = invites.get(user_id)
        status = (
            COMING
            if user_id in coming and user_id not in removed
            else _status(user_id, invite, removed, user_id in ships_of)
        )
        main = mains.get(user_id)
        row = {
            "user_id": user_id,
            "is_fc": user_id == fleet.created_by_id,
            "character_id": main.character_id if main else None,
            "character_name": (
                main.character_name if main else f"User {user_id}"
            ),
            "corporation_name": (
                corporations.get(main.corporation_id) if main else None
            ),
            "status": status,
            "ships": ships_of.get(user_id, []),
        }
        if invite:
            row |= _invite_fields(fleet, invite, seats, leak_trace)
        pilots.append(row)
    for rows in strangers:
        pilots.append(
            {
                "character_id": rows[0]["character_id"],
                "character_name": rows[0]["character_name"],
                "status": COMING,
                "ships": rows,
            }
        )
    return sorted(pilots, key=lambda row: row["character_name"].lower())


def coming_count(pilots: list[dict]) -> int:
    """Players who are coming, without those who might not make it."""
    return sum(
        row["status"] == COMING
        and row.get("confidence") != EveFleetInvite.CONFIDENCE_LOW
        for row in pilots
    )


def seen_by_pilot(pilots: list[dict], own_user_id: int | None) -> list[dict]:
    """Who is coming, for a viewer who doesn't manage the invites: nothing
    about anyone's invite. With ``own_user_id`` only that pilot, for a fleet
    that hides its names."""
    return [
        {
            key: row.get(key)
            for key in (
                "character_id",
                "character_name",
                "corporation_name",
                "status",
                "ships",
            )
        }
        for row in pilots
        if row["status"] == COMING
        and (own_user_id is None or row.get("user_id") == own_user_id)
    ]


def likely_by_seat(
    fleet: EveFleet, now: datetime | None = None
) -> dict[int, int] | None:
    """Seat -> how many of the pilots asked to fill it who haven't answered
    will probably come: the sum of their own chances, each lowered by how
    long they have been silent. None until past invites tell."""
    now = now or timezone.now()
    chances = CHANCES.get_or_queue()
    if not chances:
        return None
    invites = list(
        EveFleetInvite.objects.live()
        .filter(
            eve_fleet=fleet,
            answer=EveFleetInvite.ANSWER_PENDING,
            ship_type_id__isnull=False,
        )
        .exclude(dm_delivered=False)
    )
    if not invites:
        return {}
    seats = seats_by_hull(fleet, {i.ship_type_id for i in invites})
    silence = SILENCE.get_or_queue() or {}
    _, flown = fleets_flown({i.user_id for i in invites}, fleet.start_time)
    sums: dict[int, float] = defaultdict(float)
    for invite in invites:
        seat = seats.get(invite.ship_type_id)
        if seat is None:
            continue
        chance = chances.get(group_from(flown.get(invite.user_id, 0)), 0)
        waited = now - (invite.sent_at or invite.created_at)
        sums[seat.id] += chance * silence_weight(silence, waited)
    return {seat_id: round(total) for seat_id, total in sums.items()}


def seat_rows(fleet: EveFleet, *, manages: bool, likely: bool) -> list[dict]:
    """The ship cards: ``target_progress`` with who was asked and hasn't
    answered, and with ``likely`` how many of those will probably come."""
    rows = target_progress(fleet)
    if not manages:
        return rows
    asked = (
        EveFleetInvite.objects.live()
        .filter(
            eve_fleet=fleet,
            answer=EveFleetInvite.ANSWER_PENDING,
            ship_type_id__isnull=False,
        )
        .exclude(dm_delivered=False)
        .values_list("ship_type_id", flat=True)
    )
    hulls = list(asked)
    seats = seats_by_hull(fleet, hulls)
    pending: dict[int, int] = defaultdict(int)
    for hull in hulls:
        if hull in seats:
            pending[seats[hull].id] += 1
    chances = likely_by_seat(fleet) if likely else None
    for row in rows:
        row["pending"] = pending[row["id"]]
        row["likely"] = None if chances is None else chances.get(row["id"], 0)
    return rows
