"""The Pilots tab on any fleet: who is coming, and what its FC does about it
(ask for another ship, remove, expire). See docs/fleets/private-fleets.md."""

from app.errors import ErrorResponse
from authentication import AuthBearer
from fleets.endpoints.helpers import (
    _fleet_authorized,
    sees_all_volunteers,
)
from fleets.endpoints.private.invites import (
    _private_fleet,
    can_change_pilots,
    can_manage_invites,
    can_see_owners,
)
from fleets.endpoints.private.schemas import (
    AnotherShipRequest,
    ExpireInvitesRequest,
    FleetPilot,
    FleetPilotSeat,
    FleetPilotsResponse,
    InviteIdsResponse,
    PilotCountResponse,
    RemovePilotsRequest,
    RestoreInvitesRequest,
)
from fleets.helpers.fleet_pilots import (
    coming_count,
    fleet_pilots,
    seat_rows,
    seen_by_pilot,
)
from fleets.helpers.pilot_actions import (
    ask_for_another_ship,
    expire_invites,
    remove_pilots,
    restore_invites,
)
from fleets.helpers.private_fleets import PrivateFleetError
from fleets.helpers.private_visibility import sees_every_private_fleet
from fleets.models import EveFleet

_ERRORS = {400: ErrorResponse, 403: None, 404: None}


def get_fleet_pilots(request, fleet_id: int):
    fleet = (
        EveFleet.objects.select_related("created_by")
        .filter(id=fleet_id)
        .first()
    )
    if fleet is None:
        return 404, None
    if not _fleet_authorized(request, fleet):
        return 403, None
    user = request.user
    manages = can_manage_invites(user, fleet)
    sees_all = sees_all_volunteers(user, fleet)
    pilots = fleet_pilots(
        fleet,
        leak_trace=fleet.invite_only and sees_every_private_fleet(user),
    )
    seen = (
        pilots
        if manages and sees_all
        else seen_by_pilot(pilots, None if sees_all else user.pk)
    )
    return 200, FleetPilotsResponse(
        fleet_id=fleet.id,
        can_manage=manages,
        can_change=can_change_pilots(user, fleet),
        names_hidden=not sees_all,
        coming=coming_count(pilots),
        pilots=[FleetPilot(**pilot) for pilot in seen],
        seats=[
            FleetPilotSeat(**row)
            for row in seat_rows(
                fleet, manages=manages, likely=can_see_owners(user, fleet)
            )
        ],
    )


def _changed(request, fleet_id: int, change):
    """Run ``change`` on a fleet the caller manages; its result, or what to
    answer with."""
    fleet = _private_fleet(request, fleet_id)
    if isinstance(fleet, tuple):
        return None, fleet
    # A fleet that started is refused in words, below.
    if fleet.status == "pending" and not can_change_pilots(
        request.user, fleet
    ):
        return None, (403, None)
    try:
        return change(fleet), None
    except PrivateFleetError as exc:
        return None, (exc.status_code, ErrorResponse(detail=str(exc)))


def post_another_ship(request, fleet_id: int, payload: AnotherShipRequest):
    asked, refused = _changed(
        request,
        fleet_id,
        lambda fleet: ask_for_another_ship(
            fleet,
            sent_by=request.user,
            user_ids=payload.user_ids,
            volunteer_ids=payload.volunteer_ids,
            note=payload.note,
        ),
    )
    return refused or (200, PilotCountResponse(pilots=asked))


def post_remove_pilots(request, fleet_id: int, payload: RemovePilotsRequest):
    removed, refused = _changed(
        request,
        fleet_id,
        lambda fleet: remove_pilots(
            fleet,
            removed_by=request.user,
            user_ids=payload.user_ids,
            note=payload.note,
        ),
    )
    return refused or (200, PilotCountResponse(pilots=removed))


def post_expire_invites(request, fleet_id: int, payload: ExpireInvitesRequest):
    ids, refused = _changed(
        request,
        fleet_id,
        lambda fleet: expire_invites(fleet, payload.invite_ids),
    )
    return refused or (200, InviteIdsResponse(invite_ids=ids))


def post_restore_invites(
    request, fleet_id: int, payload: RestoreInvitesRequest
):
    ids, refused = _changed(
        request,
        fleet_id,
        lambda fleet: restore_invites(fleet, payload.invite_ids),
    )
    return refused or (200, InviteIdsResponse(invite_ids=ids))


def _post(path: str, response, description: str, view):
    return (
        "post",
        "/{fleet_id}" + path,
        {
            "auth": AuthBearer(),
            "response": {200: response, **_ERRORS},
            "description": description,
        },
        view,
    )


ROUTES = (
    (
        "get",
        "/{fleet_id}/pilots",
        {
            "auth": AuthBearer(),
            "response": {200: FleetPilotsResponse, 403: None, 404: None},
            "description": (
                "Who is coming, one row per player with their ships. Who "
                "manages the fleet's invites also gets who hasn't answered, "
                "who is out, and each invite."
            ),
        },
        get_fleet_pilots,
    ),
    _post(
        "/pilots/another-ship",
        PilotCountResponse,
        "Take these pilots' ships, or these ships, off an upcoming fleet and "
        "ask the pilots for another over Discord. They stay invited.",
        post_another_ship,
    ),
    _post(
        "/pilots/remove",
        PilotCountResponse,
        "Take these pilots off an upcoming fleet and tell them over Discord. "
        "They can't join it or be invited to it again.",
        post_remove_pilots,
    ),
    _post(
        "/invites/expire",
        InviteIdsResponse,
        "End the invites nobody answered: these, or all of them. They don't "
        "count toward the weekly cap any more.",
        post_expire_invites,
    ),
    _post(
        "/invites/restore",
        InviteIdsResponse,
        "Undo an expiry. Leaves out pilots another standard fleet invited "
        "meanwhile.",
        post_restore_invites,
    ),
)
