"""What an FC does to the pilots of an upcoming fleet: ask for another ship,
take them off it, expire an invite nobody answered and undo that.
See docs/fleets/private-fleets.md, "Remove and expire"."""

from __future__ import annotations

from collections import defaultdict

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from app.links import fleet_url
from eveonline.models import EveCharacter
from fleets.helpers.private_fleets import (
    PrivateFleetError,
    capped_user_ids,
    check_not_started,
    is_capped_fleet,
    queue_answer_followups,
    removed_user_ids,
    target_progress,
)
from fleets.models import (
    EveFleet,
    EveFleetComing,
    EveFleetInvite,
    EveFleetInviteWave,
    EveFleetRemoval,
    EveFleetRoleVolunteer,
    EveFleetShipVolunteer,
)
from notifications.service import notify_users
from notifications.types.fleets import (
    FLEET_ANOTHER_SHIP,
    FLEET_REMOVED,
)


def _locked(fleet: EveFleet, user_ids=()) -> EveFleet:
    """The fleet as it is now, held until the change commits: a double press
    or a second FC waits here. ``user_ids`` are held first, as a pilot who
    signs up holds their own account. Call inside ``transaction.atomic()``."""
    list(
        User.objects.select_for_update()
        .filter(id__in=list(user_ids))
        .order_by("id")
        .values_list("id", flat=True)
    )
    fleet = EveFleet.objects.select_for_update().get(id=fleet.id)
    check_not_started(fleet)
    return fleet


def _owners(fleet: EveFleet, model) -> dict[int, int]:
    """Sign-up id -> pilot, for a model keyed by character."""
    rows = list(
        model.objects.filter(eve_fleet=fleet).values_list("id", "character_id")
    )
    users = dict(
        EveCharacter.objects.filter(
            character_id__in={character_id for _, character_id in rows},
            user_id__isnull=False,
        ).values_list("character_id", "user_id")
    )
    return {
        row_id: users[character_id]
        for row_id, character_id in rows
        if character_id in users
    }


def _role_user_ids(fleet: EveFleet) -> set[int]:
    return set(_owners(fleet, EveFleetRoleVolunteer).values())


def _coming(fleet: EveFleet, ships: dict[int, int]) -> set[int]:
    """Who is coming, as the Pilots tab lists them (fleet_pilots). Nobody
    who hasn't answered or sits out: this is no way around Re-ping."""
    invites = EveFleetInvite.objects.live().filter(eve_fleet=fleet)
    answered = {
        answer: set(
            invites.filter(answer=answer).values_list("user_id", flat=True)
        )
        for answer in (EveFleetInvite.ANSWER_IN, EveFleetInvite.ANSWER_OUT)
    }
    coming = EveFleetComing.objects.filter(eve_fleet=fleet)
    everyone = {
        *ships.values(),
        *coming.values_list("user_id", flat=True),
        *answered[EveFleetInvite.ANSWER_IN],
        *(_role_user_ids(fleet) - answered[EveFleetInvite.ANSWER_OUT]),
    }
    return everyone - removed_user_ids(fleet)


def _on_fleet(fleet: EveFleet, ships: dict[int, int]) -> set[int]:
    """Everyone signed up or invited, except who was removed already."""
    invited = EveFleetInvite.objects.live().filter(eve_fleet=fleet)
    coming = EveFleetComing.objects.filter(eve_fleet=fleet)
    everyone = {
        *ships.values(),
        *_role_user_ids(fleet),
        *invited.values_list("user_id", flat=True),
        *coming.values_list("user_id", flat=True),
    }
    return everyone - removed_user_ids(fleet)


def _forget(fleet: EveFleet) -> None:
    """After the commit: the desktop app's cached list of who is coming."""
    # pylint: disable=import-outside-toplevel
    from fleets.helpers.fleet_window import forget_fleet_window

    transaction.on_commit(lambda: forget_fleet_window(fleet.id))


def _context(fleet: EveFleet, sent_by, note: str) -> dict:
    # pylint: disable=import-outside-toplevel
    from fleets.helpers.private_fleet_discord import fc_name, fleet_title

    return {
        "fleet_id": fleet.id,
        "title": fleet_title(fleet),
        "start": fleet.start_time.strftime("%a %d %b, %H:%M EVE"),
        # Another Strategic FC may do it on a private fleet.
        "fc": (
            fc_name(fleet)
            if sent_by and sent_by.pk == fleet.created_by_id
            else "The FC"
        ),
        "note": (note or "").strip()[:300],
        "private": fleet.invite_only,
    }


def _notify(fleet, user_ids, ntype, context, *, what, ships=None) -> None:
    """Queue the DMs once the change is saved. ``what`` the DM is about: a
    pilot gets one for it. ``ships``: pilot -> the names that came off."""
    if not user_ids:
        return
    users = list(
        User.objects.filter(id__in=user_ids, is_active=True).order_by("id")
    )
    transaction.on_commit(
        lambda: notify_users(
            users,
            ntype.key,
            context,
            idempotency_key=f"{ntype.key}:{fleet.id}:{what}",
            stagger_rate_limited_channels=True,
            user_contexts={
                user_id: {"ships": (ships or {}).get(user_id, [])}
                for user_id in user_ids
            },
        )
    )


def _still_needed(fleet: EveFleet) -> str:
    return ", ".join(
        f"{row['short']} {row['name']}"
        for row in target_progress(fleet)
        if row["short"]
    )


def ask_for_another_ship(
    fleet: EveFleet, *, sent_by, user_ids=(), volunteer_ids=(), note: str = ""
) -> int:
    """Take these ships, or all of these pilots' ships, off the fleet and ask
    the pilots to bring another. They stay invited or coming. Returns how
    many pilots were asked."""
    with transaction.atomic():
        before = _owners(fleet, EveFleetShipVolunteer)
        fleet = _locked(
            fleet,
            {*user_ids, *(before[i] for i in volunteer_ids if i in before)},
        )
        owners = _owners(fleet, EveFleetShipVolunteer)
        picked = set(user_ids) & _coming(fleet, owners)
        ships = {
            row_id
            for row_id, user_id in owners.items()
            if (row_id in set(volunteer_ids) and row_id in before)
            or user_id in picked
        }
        asked = picked | {owners[row_id] for row_id in ships}
        if not asked:
            raise PrivateFleetError("They aren't on this fleet any more")
        names: dict[int, list[str]] = defaultdict(list)
        rows = EveFleetShipVolunteer.objects.filter(
            id__in=ships
        ).select_related("fitting", "fleet_fitting")
        for row in rows:
            names[owners[row.id]].append(row.target_name)
        # Each delete tells the pilot's invite, which goes back to no answer
        # with their last ship (fleets/signals.py).
        rows.delete()
        without = asked - {
            user_id
            for row_id, user_id in owners.items()
            if row_id not in ships
        }
        invites = EveFleetInvite.objects.live().filter(
            eve_fleet=fleet, user_id__in=without
        )
        invited = set(invites.values_list("user_id", flat=True))
        # They answer again with the next ship, and how sure they are.
        invites.update(confidence="")
        _unanswer(invites)
        # Without an invite to answer, they are coming with no ship yet.
        EveFleetComing.objects.bulk_create(
            [
                EveFleetComing(eve_fleet=fleet, user_id=user_id)
                for user_id in sorted(without - invited)
            ],
            ignore_conflicts=True,
        )
        EveFleetComing.objects.filter(
            eve_fleet=fleet, user_id__in=invited
        ).delete()
        _forget(fleet)
        context = _context(fleet, sent_by, note)
        context["url"] = fleet_url(fleet.id)
        context["needed"] = _still_needed(fleet)
        # One DM for each time ships come off. Who had none is asked at most
        # once a day.
        _notify(
            fleet,
            set(names),
            FLEET_ANOTHER_SHIP,
            context,
            what=f"ships:{max(ships, default=0)}:{len(ships)}",
            ships=names,
        )
        _notify(
            fleet,
            asked - set(names),
            FLEET_ANOTHER_SHIP,
            context,
            what=f"day:{timezone.now():%Y%m%d}",
        )
    return len(asked)


def _unanswer(invites) -> None:
    """In with no ship, then asked for one: that is no answer yet."""
    for invite in invites.filter(answer=EveFleetInvite.ANSWER_IN):
        invite.answer = EveFleetInvite.ANSWER_PENDING
        invite.answered_at = None
        invite.save(update_fields=["answer", "answered_at"])
        queue_answer_followups(invite)


def remove_pilots(
    fleet: EveFleet, *, removed_by, user_ids, note: str = ""
) -> int:
    """Take these pilots off the fleet for good. Their ships and roles go,
    their invite ends and they can't come back. Returns how many."""
    with transaction.atomic():
        fleet = _locked(fleet, user_ids)
        if fleet.created_by_id in set(user_ids):
            raise PrivateFleetError("The fleet's FC can't be removed")
        ships = _owners(fleet, EveFleetShipVolunteer)
        roles = _owners(fleet, EveFleetRoleVolunteer)
        gone = set(user_ids) & _on_fleet(fleet, ships)
        if not gone:
            raise PrivateFleetError("They aren't on this fleet any more")
        # First, so the deletes below don't ask them to answer again.
        EveFleetRemoval.objects.bulk_create(
            [
                EveFleetRemoval(
                    eve_fleet=fleet, user_id=user_id, removed_by=removed_by
                )
                for user_id in sorted(gone)
            ]
        )
        for model, owners in (
            (EveFleetShipVolunteer, ships),
            (EveFleetRoleVolunteer, roles),
        ):
            model.objects.filter(
                id__in=[i for i, user_id in owners.items() if user_id in gone]
            ).delete()
        EveFleetComing.objects.filter(
            eve_fleet=fleet, user_id__in=gone
        ).delete()
        for invite in EveFleetInvite.objects.unexpired().filter(
            eve_fleet=fleet, user_id__in=gone
        ):
            invite.answer = EveFleetInvite.ANSWER_OUT
            invite.confidence = ""
            # Saved one by one: fleet voice listens (voice/signals.py).
            invite.save(update_fields=["answer", "confidence"])
            queue_answer_followups(invite)
        _forget(fleet)
        _notify(
            fleet,
            gone,
            FLEET_REMOVED,
            _context(fleet, removed_by, note),
            what="removed",
        )
    return len(gone)


def _queue_dm_edits(fleet: EveFleet, invite_ids: list[int]) -> None:
    # pylint: disable=import-outside-toplevel
    from discord.outbox import on_commit_enqueue
    from fleets.tasks import update_private_fleet_dms

    if invite_ids:
        on_commit_enqueue(
            update_private_fleet_dms,
            (fleet.id, invite_ids, timezone.now().isoformat()),
            context=f"fleet {fleet.id} expired invites",
        )


def _send_unsent(fleet: EveFleet, invite_ids: list[int]) -> None:
    """Invites that expired before their DM went out: their send left them
    out, so it runs again for those."""
    # pylint: disable=import-outside-toplevel
    from discord.outbox import on_commit_enqueue
    from fleets.tasks import send_fleet_invite_wave

    waves = EveFleetInviteWave.objects.filter(
        id__in=EveFleetInvite.objects.filter(
            id__in=invite_ids, dm_delivered__isnull=True
        ).values("wave_id"),
        finished_at__isnull=False,
    )
    for wave in list(waves):
        wave.finished_at = None
        wave.save(update_fields=["finished_at"])
        on_commit_enqueue(
            send_fleet_invite_wave,
            (wave.id,),
            context=f"fleet {fleet.id} wave {wave.number} again",
        )


def expire_invites(fleet: EveFleet, invite_ids=None) -> list[int]:
    """End these invites, or every one without an answer. Only those still
    without one: a pilot who just answered keeps their place. Returns the
    invites that ended, for Undo."""
    with transaction.atomic():
        pending = EveFleetInvite.objects.live().filter(
            eve_fleet=fleet, answer=EveFleetInvite.ANSWER_PENDING
        )
        if invite_ids is not None:
            pending = pending.filter(id__in=list(invite_ids))
        fleet = _locked(fleet, pending.values_list("user_id", flat=True))
        # Signed up for a role: coming, without having answered.
        pending = pending.exclude(user_id__in=_role_user_ids(fleet))
        ids = list(pending.order_by("id").values_list("id", flat=True))
        EveFleetInvite.objects.filter(
            id__in=ids, answer=EveFleetInvite.ANSWER_PENDING
        ).update(expired_at=timezone.now())
        _queue_dm_edits(fleet, ids)
    return ids


def restore_invites(fleet: EveFleet, invite_ids) -> list[int]:
    """Undo an expiry. On a standard fleet, a pilot another fleet invited
    meanwhile keeps that invite, the one a week they get."""
    with transaction.atomic():
        rows = dict(
            EveFleetInvite.objects.filter(
                eve_fleet=fleet,
                id__in=list(invite_ids),
                expired_at__isnull=False,
            ).values_list("id", "user_id")
        )
        # Their accounts too, as a send does: two fleets can't both invite
        # one pilot.
        fleet = _locked(fleet, rows.values())
        if is_capped_fleet(fleet):
            capped = capped_user_ids(rows.values())
            rows = {i: u for i, u in rows.items() if u not in capped}
        ids = sorted(rows)
        EveFleetInvite.objects.filter(id__in=ids).update(expired_at=None)
        _queue_dm_edits(fleet, ids)
        _send_unsent(fleet, ids)
    return ids
