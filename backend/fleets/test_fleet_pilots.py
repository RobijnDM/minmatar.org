"""The Pilots tab's API: who is coming, asking for another ship, removing,
expiring and its Undo, and who is likely to come
(docs/fleets/private-fleets.md, "Pilots tab")."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from eveonline.models import EveCharacter
from fleets.helpers.invite_chance import (
    CHANCES,
    GROUPS_FROM,
    SILENCE,
    compute_chances,
    compute_silence,
    silence_weight,
)
from fleets.helpers.invite_feedback import live_cohort
from fleets.helpers.invite_rsvp import (
    OPEN_MAX_AGE,
    RsvpError,
    invite_for_token,
    mint_token,
)
from fleets.helpers.private_fleet_discord import answered_payload
from fleets.helpers.private_fleets import (
    STANDARD_REPING_COOLDOWN,
    capped_user_ids,
    invite_totals,
    send_wave,
    stop_fleet_invites,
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
from fleets.tasks import send_fleet_invite_wave, update_private_fleet_dms
from fleets.test_fleet_seats import SeatsTestBase
from fleets.test_private_fleets import (  # noqa: F401 pylint: disable=unused-import
    VIEW,
    setUpModule,
    tearDownModule,
)
from fleets.test_ship_targets import GUARDIAN, LIF, REVELATION
from notifications.models import NotificationDelivery
from taskboard.rules import collect_fleet_invite
from tribes.tests.publishing_fixtures import make_user


class PilotsTestBase(SeatsTestBase):
    def setUp(self):
        super().setUp()
        patcher = patch("discord.outbox.on_commit_enqueue")
        patcher.start()
        self.addCleanup(patcher.stop)
        # A plain FC: any alliance pilot who made a standard fleet.
        self.fc = make_user("plainfc", perms=VIEW, character_name="Rorik")

    def asked(self, fleet, *users, ship=None):
        """Invited and the DM arrived."""
        send_wave(
            fleet,
            sent_by=self.strat,
            user_ids=[u.id for u in users] if ship is None else (),
            seats={u.id: ship for u in users} if ship else None,
        )
        EveFleetInvite.objects.filter(eve_fleet=fleet, user__in=users).update(
            dm_delivered=True, sent_at=timezone.now()
        )
        fleet.invite_waves.update(finished_at=timezone.now())
        return [
            EveFleetInvite.objects.get(eve_fleet=fleet, user=u) for u in users
        ]

    def tab(self, fleet, user=None):
        response = self.call("get", f"/{fleet.id}/pilots", user or self.strat)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def status_of(self, fleet, pilot, viewer=None):
        rows = self.tab(fleet, viewer)["pilots"]
        return next(
            (
                row["status"]
                for row in rows
                if row["character_name"] == self.name(pilot)
            ),
            None,
        )

    def name(self, user):
        return EveCharacter.objects.filter(user=user).first().character_name

    def post(self, fleet, path, data, user=None):
        with (
            patch("notifications.service.deliver_notification.delay"),
            patch("notifications.service.deliver_notification.apply_async"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            return self.call(
                "post", f"/{fleet.id}{path}", user or self.strat, data
            )

    def remove(self, fleet, *users, **data):
        return self.post(
            fleet,
            "/pilots/remove",
            {"user_ids": [u.id for u in users], **data},
        )

    def told(self, user, kind):
        return list(
            NotificationDelivery.objects.filter(
                user=user, notification_type=kind
            )
        )


class PilotListTests(PilotsTestBase):
    def test_every_pilot_has_one_row_and_a_status(self):
        fleet = self.standard_fleet()
        seat = self.line(fleet, "Logistics", 5, types=[GUARDIAN])
        self.asked(fleet, self.pilot, ship=GUARDIAN)
        self.volunteer(fleet, self.outsider, ship_type_id=LIF)
        EveFleetComing.objects.create(eve_fleet=fleet, user=self.no_discord)
        tab = self.tab(fleet)
        rows = {row["character_name"]: row for row in tab["pilots"]}
        asked = rows[self.name(self.pilot)]
        self.assertEqual(asked["status"], "pending")
        self.assertEqual(asked["asked_seat_id"], seat.id)
        self.assertEqual(asked["asked_ship_type_id"], GUARDIAN)
        signed = rows[self.name(self.outsider)]
        self.assertEqual(signed["status"], "coming")
        self.assertIsNone(signed["invite_id"])
        # A Lif fills no card: another ship.
        self.assertIsNone(signed["ships"][0]["seat_id"])
        self.assertEqual(
            rows[self.name(self.no_discord)]["ships"], [], "no ship yet"
        )
        self.assertEqual(tab["coming"], 2)
        self.assertEqual(tab["seats"][0]["pending"], 1)

    def test_more_pilots_cost_no_more_queries(self):
        fleet = self.private_fleet()
        self.asked(fleet, self.pilot)
        self.volunteer(fleet, self.pilot)
        self.tab(fleet)
        with CaptureQueriesContext(connection) as one:
            self.tab(fleet)
        more = [
            make_user(f"more{n}", perms=VIEW, character_name=f"More {n}")
            for n in range(4)
        ]
        self.asked(fleet, *more)
        for user in more[:2]:
            self.volunteer(fleet, user)
        with CaptureQueriesContext(connection) as many:
            self.assertEqual(len(self.tab(fleet)["pilots"]), 5)
        self.assertLessEqual(len(many), len(one))

    def test_an_alts_ship_is_on_its_players_row(self):
        fleet = self.standard_fleet()
        seat = self.line(fleet, "Logistics", 5, types=[GUARDIAN])
        self.volunteer(fleet, self.pilot, ship_type_id=LIF)
        EveCharacter.objects.create(
            character_id=555002, character_name="Alt", user=self.pilot
        )
        EveFleetShipVolunteer.objects.create(
            eve_fleet=fleet,
            character_id=555002,
            character_name="Alt",
            ship_type_id=GUARDIAN,
            ship_name="Guardian",
        )
        tab = self.tab(fleet)
        self.assertEqual(len(tab["pilots"]), 1)
        self.assertEqual(
            [
                (s["character_name"], s["seat_id"])
                for s in tab["pilots"][0]["ships"]
            ],
            [(self.name(self.pilot), None), ("Alt", seat.id)],
        )

    def test_might_not_make_it_isnt_counted(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        self.volunteer(fleet, self.pilot)
        self.assertEqual(self.tab(fleet)["coming"], 1)
        EveFleetInvite.objects.update(confidence="low")
        tab = self.tab(fleet)
        self.assertEqual(tab["coming"], 0)
        self.assertEqual(tab["pilots"][0]["status"], "coming")
        self.assertEqual(tab["pilots"][0]["confidence"], "low")

    def test_a_pilot_sees_who_is_coming_and_nothing_about_invites(self):
        fleet = self.standard_fleet(hide_volunteers=False)
        self.line(fleet, "Logistics", 5, types=[GUARDIAN])
        self.asked(fleet, self.pilot, self.outsider)
        self.volunteer(fleet, self.pilot)
        tab = self.tab(fleet, self.no_discord)
        self.assertFalse(tab["can_manage"])
        self.assertEqual(
            [row["character_name"] for row in tab["pilots"]],
            [self.name(self.pilot)],
        )
        row = tab["pilots"][0]
        for key in ("user_id", "invite_id", "invited_at", "answered_at"):
            self.assertIsNone(row[key], key)
        self.assertEqual(row["confidence"], "")
        self.assertIsNone(tab["seats"][0]["pending"])
        self.assertIsNone(tab["seats"][0]["likely"])

    def test_hidden_names_leave_a_pilot_their_own_row_and_the_count(self):
        fleet = self.standard_fleet(hide_volunteers=True)
        self.volunteer(fleet, self.pilot)
        self.volunteer(fleet, self.outsider)
        tab = self.tab(fleet, self.pilot)
        self.assertTrue(tab["names_hidden"])
        self.assertEqual(tab["coming"], 2)
        self.assertEqual(
            [row["character_name"] for row in tab["pilots"]],
            [self.name(self.pilot)],
        )

    def test_a_private_fleet_stays_hidden(self):
        fleet = self.private_fleet()
        response = self.call("get", f"/{fleet.id}/pilots", self.outsider)
        self.assertEqual(response.status_code, 404)


class AnotherShipTests(PilotsTestBase):
    PATH = "/pilots/another-ship"

    def test_an_invited_pilot_goes_back_to_pending_and_is_told(self):
        fleet = self.standard_fleet()
        self.line(fleet, "Logistics", 5, types=[GUARDIAN])
        self.asked(fleet, self.pilot)
        self.volunteer(fleet, self.pilot, ship_type_id=REVELATION)
        EveFleetInvite.objects.update(confidence="medium")
        response = self.post(
            fleet,
            self.PATH,
            {"user_ids": [self.pilot.id], "note": "We need logi"},
        )
        self.assertEqual(response.json(), {"pilots": 1})
        self.assertFalse(EveFleetShipVolunteer.objects.exists())
        self.assertEqual(self.status_of(fleet, self.pilot), "pending")
        invite = EveFleetInvite.objects.get()
        self.assertEqual(invite.confidence, "")
        [delivery] = self.told(self.pilot, "fleets.another_ship")
        text = delivery.payload["discord_message"]
        self.assertIn("instead of your Revelation", text)
        self.assertIn("> We need logi", text)
        self.assertIn("Still needed: 5 Logistics", text)
        # They can bring another.
        self.volunteer(fleet, self.pilot, ship_type_id=GUARDIAN)
        self.assertEqual(self.status_of(fleet, self.pilot), "coming")

    def test_a_pilot_without_an_invite_keeps_coming_with_no_ship(self):
        fleet = self.standard_fleet()
        self.volunteer(fleet, self.pilot)
        self.post(fleet, self.PATH, {"user_ids": [self.pilot.id]})
        row = self.tab(fleet)["pilots"][0]
        self.assertEqual((row["status"], row["ships"]), ("coming", []))

    def test_one_ship_leaves_the_others(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        kept = self.volunteer(fleet, self.pilot, ship_type_id=GUARDIAN)
        EveCharacter.objects.create(
            character_id=555002, character_name="Alt", user=self.pilot
        )
        gone = EveFleetShipVolunteer.objects.create(
            eve_fleet=fleet,
            character_id=555002,
            character_name="Alt",
            ship_type_id=LIF,
            ship_name="Lif",
        )
        self.post(fleet, self.PATH, {"volunteer_ids": [gone.id]})
        self.assertEqual(
            list(EveFleetShipVolunteer.objects.values_list("id", flat=True)),
            [kept.id],
        )
        self.assertEqual(self.status_of(fleet, self.pilot), "coming")
        self.assertEqual(len(self.told(self.pilot, "fleets.another_ship")), 1)

    def test_in_without_a_ship_is_asked_too(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        EveFleetInvite.objects.update(answer="in", answered_at=timezone.now())
        self.post(fleet, self.PATH, {"user_ids": [self.pilot.id]})
        self.assertEqual(self.status_of(fleet, self.pilot), "pending")

    def test_two_ships_asked_about_in_turn_tell_the_pilot_twice(self):
        fleet = self.standard_fleet()
        self.volunteer(fleet, self.pilot)
        self.volunteer(fleet, self.pilot, LIF)
        for ship in list(fleet.ship_volunteers.all()):
            self.post(
                fleet, "/pilots/another-ship", {"volunteer_ids": [ship.id]}
            )
        self.assertEqual(len(self.told(self.pilot, "fleets.another_ship")), 2)

    def test_who_hasnt_answered_or_is_out_isnt_asked(self):
        fleet = self.standard_fleet()
        _, out = self.asked(fleet, self.pilot, self.outsider)
        EveFleetInvite.objects.filter(id=out.id).update(answer="out")
        response = self.post(
            fleet,
            "/pilots/another-ship",
            {"user_ids": [self.pilot.id, self.outsider.id]},
        )
        self.assertEqual(response.status_code, 400)

    def test_another_fleets_ship_is_left_alone(self):
        fleet, other = self.standard_fleet(), self.standard_fleet()
        ship = self.volunteer(other, self.pilot)
        response = self.post(fleet, self.PATH, {"volunteer_ids": [ship.id]})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(EveFleetShipVolunteer.objects.exists())


class RemoveTests(PilotsTestBase):
    def test_a_removed_pilot_is_off_and_told_softly(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        self.volunteer(fleet, self.pilot)
        character = EveCharacter.objects.get(user=self.pilot)
        EveFleetRoleVolunteer.objects.create(
            eve_fleet=fleet,
            character_id=character.character_id,
            character_name=character.character_name,
            role=EveFleetRoleVolunteer.ROLE_LOGI_ANCHOR,
        )
        response = self.remove(fleet, self.pilot, note="Full on dreads")
        self.assertEqual(response.json(), {"pilots": 1})
        self.assertFalse(EveFleetShipVolunteer.objects.exists())
        self.assertFalse(EveFleetRoleVolunteer.objects.exists())
        self.assertEqual(self.status_of(fleet, self.pilot), "removed")
        [delivery] = self.told(self.pilot, "fleets.removed")
        self.assertIn("Not this time", delivery.payload["title"])
        text = delivery.payload["discord_message"]
        self.assertIn(fleet.start_time.strftime("%H:%M EVE"), text)
        self.assertIn("Look out for a ping", text)
        self.assertIn("> Full on dreads", text)
        # Their invite no longer has buttons.
        invite = EveFleetInvite.objects.get()
        payload = answered_payload(invite)
        self.assertEqual(payload["embeds"][0]["title"], "Not this time")
        self.assertEqual(payload["components"], [])

    def test_a_removed_pilot_cant_join_again(self):
        fleet = self.standard_fleet()
        self.volunteer(fleet, self.pilot)
        self.remove(fleet, self.pilot)
        character = EveCharacter.objects.get(user=self.pilot)
        ships = self.call(
            "put",
            f"/{fleet.id}/my-ship-volunteers",
            self.pilot,
            {
                "selections": [
                    {
                        "character_id": character.character_id,
                        "ship_type_id": GUARDIAN,
                    }
                ]
            },
        )
        coming = self.call("post", f"/{fleet.id}/coming", self.pilot)
        role = self.call(
            "post",
            f"/{fleet.id}/role-volunteers",
            self.pilot,
            {
                "character_id": character.character_id,
                "role": EveFleetRoleVolunteer.ROLE_LOGI_ANCHOR,
            },
        )
        for response in (ships, coming, role):
            self.assertEqual(response.status_code, 400, response.content)
            self.assertIn("took you off", response.json()["detail"])
        self.assertFalse(EveFleetShipVolunteer.objects.exists())
        self.assertFalse(EveFleetComing.objects.exists())
        page = self.call("get", f"/{fleet.id}", self.pilot).json()
        self.assertEqual(page["my_join_block"], "removed")

    def test_a_removed_pilot_cant_be_invited_again(self):
        fleet = self.standard_fleet()
        self.volunteer(fleet, self.pilot)
        self.remove(fleet, self.pilot)
        preview = self.call(
            "post",
            f"/{fleet.id}/invites/preview",
            self.strat,
            {"user_ids": [self.pilot.id]},
        ).json()
        self.assertEqual((preview["removed"], preview["new"]), (1, 0))
        sent = self.call(
            "post",
            f"/{fleet.id}/invites/waves",
            self.strat,
            {"user_ids": [self.pilot.id]},
        )
        self.assertEqual(sent.status_code, 400)
        found = self.call(
            "get",
            f"/{fleet.id}/invites/candidates?q={self.name(self.pilot)}",
            self.strat,
        ).json()
        self.assertEqual(
            [row["blocked"] for row in found if row["kind"] == "pilot"],
            ["removed"],
        )

    def test_a_removed_pilot_isnt_recommended(self):
        fleet = self.standard_fleet()
        line = self.line(fleet, "Logistics", 5, types=[GUARDIAN])
        self.own(self.pilot, GUARDIAN)
        self.assertEqual(len(self.pilots(fleet, line)), 1)
        self.volunteer(fleet, self.pilot)
        self.remove(fleet, self.pilot)
        self.assertEqual(self.pilots(fleet, line), [])

    def test_removal_ends_sight_of_a_private_fleet(self):
        fleet = self.private_fleet()
        self.asked(fleet, self.pilot)
        self.assertEqual(
            self.call("get", f"/{fleet.id}", self.pilot).status_code, 200
        )
        self.remove(fleet, self.pilot)
        self.assertEqual(
            self.call("get", f"/{fleet.id}", self.pilot).status_code, 404
        )
        [delivery] = self.told(self.pilot, "fleets.removed")
        self.assertIn("Invite only", delivery.payload["discord_message"])

    def test_a_removal_counts_toward_the_weekly_cap(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        self.remove(fleet, self.pilot)
        self.assertEqual(capped_user_ids([self.pilot.id]), {self.pilot.id})

    def test_the_fc_stays_and_a_stranger_is_refused(self):
        fleet = self.standard_fleet()
        self.assertEqual(self.remove(fleet, self.strat).status_code, 400)
        self.assertEqual(self.remove(fleet, self.pilot).status_code, 400)
        self.assertFalse(EveFleetRemoval.objects.exists())

    def test_a_second_press_tells_nobody_twice(self):
        fleet = self.standard_fleet()
        self.volunteer(fleet, self.pilot)
        self.remove(fleet, self.pilot)
        self.assertEqual(self.remove(fleet, self.pilot).status_code, 400)
        self.assertEqual(len(self.told(self.pilot, "fleets.removed")), 1)

    def test_an_allied_fcs_fleet_is_changed_by_strategic_fcs_only(self):
        fleet = self.standard_fleet(created_by=self.fc)
        EveFleet.objects.filter(id=fleet.id).update(ally_fleet=True)
        self.volunteer(fleet, self.pilot)
        inviter = make_user(
            "inviter", perms=(*VIEW, "add_evefleet"), character_name="Inviter"
        )
        tab = self.tab(fleet, inviter)
        self.assertEqual((tab["can_manage"], tab["can_change"]), (True, False))
        data = {"user_ids": [self.pilot.id]}
        response = self.post(fleet, "/pilots/remove", data, inviter)
        self.assertEqual(response.status_code, 403)
        response = self.post(fleet, "/pilots/remove", data, self.strat)
        self.assertEqual(response.status_code, 200)

    def test_only_who_manages_the_invites_and_only_before_it_starts(self):
        fleet = self.standard_fleet(created_by=self.fc)
        self.volunteer(fleet, self.pilot)
        data = {"user_ids": [self.pilot.id]}
        for path, body in (
            ("/pilots/remove", data),
            ("/pilots/another-ship", data),
            ("/invites/expire", {}),
            ("/invites/restore", {"invite_ids": []}),
        ):
            response = self.post(fleet, path, body, self.outsider)
            self.assertEqual(response.status_code, 404, path)
        fleet.status = "active"
        fleet.save()
        response = self.post(fleet, "/pilots/remove", data, self.fc)
        self.assertEqual(response.status_code, 400)
        fleet.status = "pending"
        fleet.save()
        response = self.post(fleet, "/pilots/remove", data, self.fc)
        self.assertEqual(response.status_code, 200)


class ExpireTests(PilotsTestBase):
    def expire(self, fleet, ids=None):
        response = self.post(fleet, "/invites/expire", {"invite_ids": ids})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["invite_ids"]

    def test_expire_everyone_leaves_who_answered(self):
        fleet = self.standard_fleet()
        waiting, answered = self.asked(fleet, self.pilot, self.outsider)
        self.volunteer(fleet, self.outsider)
        self.assertEqual(self.expire(fleet), [waiting.id])
        self.assertEqual(self.status_of(fleet, self.pilot), "expired")
        self.assertEqual(self.status_of(fleet, self.outsider), "coming")
        answered.refresh_from_db()
        self.assertIsNone(answered.expired_at)
        self.assertEqual(invite_totals(fleet)["pending"], 0)
        self.assertEqual(invite_totals(fleet)["invited"], 1)

    def test_expire_only_those_picked_and_undo(self):
        fleet = self.standard_fleet()
        one, other = self.asked(fleet, self.pilot, self.outsider)
        self.assertEqual(self.expire(fleet, [one.id]), [one.id])
        other.refresh_from_db()
        self.assertIsNone(other.expired_at)
        response = self.post(
            fleet, "/invites/restore", {"invite_ids": [one.id, other.id]}
        )
        self.assertEqual(response.json()["invite_ids"], [one.id])
        self.assertEqual(self.status_of(fleet, self.pilot), "pending")

    def test_undo_skips_a_pilot_another_fleet_invited_meanwhile(self):
        fleet, other = self.standard_fleet(), self.standard_fleet()
        [invite] = self.asked(fleet, self.pilot)
        self.expire(fleet)
        self.asked(other, self.pilot)
        response = self.post(
            fleet, "/invites/restore", {"invite_ids": [invite.id]}
        )
        self.assertEqual(response.json()["invite_ids"], [])
        self.assertEqual(self.status_of(fleet, self.pilot), "expired")

    def test_expired_doesnt_count_toward_the_cap_or_metrics(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        self.assertEqual(capped_user_ids([self.pilot.id]), {self.pilot.id})
        self.assertEqual(len(collect_fleet_invite({self.pilot.id})), 1)
        self.expire(fleet)
        self.assertEqual(capped_user_ids([self.pilot.id]), set())
        self.assertEqual(collect_fleet_invite({self.pilot.id}), [])
        fleet.status = "complete"
        fleet.start_time = timezone.now() - timedelta(hours=2)
        fleet.save()
        self.assertEqual(live_cohort()[0], {})

    def test_expired_invites_say_nothing_about_who_comes(self):
        users = [
            make_user(f"old{i}", perms=VIEW, character_name=f"Old {i}")
            for i in range(10)
        ]
        past = self.flew(*users)
        past.status = "pending"
        past.save()
        self.asked(past, *users)
        past.status = "complete"
        past.save()
        self.assertEqual(compute_chances()[0], 1)
        EveFleetInvite.objects.update(expired_at=timezone.now())
        self.assertEqual(compute_chances(), {})
        self.assertEqual(compute_silence(), {})

    def test_an_expired_pilot_cant_join_until_invited_again(self):
        fleet = self.private_fleet()
        [invite] = self.asked(fleet, self.pilot)
        token = mint_token(invite)
        self.expire(fleet)
        self.assertEqual(
            self.call("get", f"/{fleet.id}", self.pilot).status_code, 404
        )
        with self.assertRaises(RsvpError):
            invite_for_token(token, max_age=OPEN_MAX_AGE)
        [again] = self.asked(fleet, self.pilot)
        # The same invite, as if new: its first DM's buttons still work.
        self.assertEqual(again.id, invite.id)
        self.assertIsNone(again.expired_at)
        self.assertGreater(again.created_at, invite.created_at)
        self.assertEqual(self.status_of(fleet, self.pilot), "pending")
        self.assertEqual(
            self.call("get", f"/{fleet.id}", self.pilot).status_code, 200
        )

    def test_a_standard_fleet_tells_an_expired_pilot_to_ask_the_fc(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        self.expire(fleet)
        response = self.call("post", f"/{fleet.id}/coming", self.pilot)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Ask the FC", response.json()["detail"])
        page = self.call("get", f"/{fleet.id}", self.pilot).json()
        self.assertEqual(page["my_join_block"], "expired")
        self.assertIsNone(page["my_invite_answer"])

    def test_the_discord_invite_changes_in_place_and_back(self):
        fleet = self.standard_fleet()
        [invite] = self.asked(fleet, self.pilot)
        EveFleetInvite.objects.update(dm_channel_id=1, dm_message_id=2)
        client = MagicMock()
        with patch("fleets.tasks.discord_client", client):
            self.expire(fleet)
            update_private_fleet_dms(fleet.id, [invite.id])
            payload = client.update_message.call_args.kwargs["payload"]
            self.assertEqual(
                payload["embeds"][0]["title"], "This invite has expired"
            )
            self.assertEqual(payload["components"], [])
            self.post(fleet, "/invites/restore", {"invite_ids": [invite.id]})
            update_private_fleet_dms(fleet.id, [invite.id])
            payload = client.update_message.call_args.kwargs["payload"]
            self.assertTrue(payload["components"])

    def test_an_invite_that_expired_before_its_dm_isnt_sent(self):
        fleet = self.standard_fleet()
        send_wave(fleet, sent_by=self.strat, user_ids=[self.pilot.id])
        self.expire(fleet)
        with patch("fleets.tasks._send_invite_dm") as send:
            send_fleet_invite_wave(fleet.invite_waves.get().id)
        send.assert_not_called()

    def test_undo_sends_the_dms_the_expiry_held_back(self):
        fleet = self.standard_fleet()
        send_wave(fleet, sent_by=self.strat, user_ids=[self.pilot.id])
        wave = fleet.invite_waves.get()
        ids = self.expire(fleet)
        send_fleet_invite_wave(wave.id)
        with patch("discord.outbox.on_commit_enqueue") as queue:
            self.post(fleet, "/invites/restore", {"invite_ids": ids})
        queued = [call.args[:2] for call in queue.call_args_list]
        self.assertIn((send_fleet_invite_wave, (wave.id,)), queued)
        with patch("fleets.tasks._send_invite_dm") as send:
            send_fleet_invite_wave(wave.id)
        self.assertEqual(send.call_args.args[0].id, ids[0])

    def test_an_invite_sent_again_meanwhile_gets_one_dm(self):
        fleet = self.standard_fleet()
        send_wave(
            fleet,
            sent_by=self.strat,
            user_ids=[self.pilot.id, self.outsider.id],
        )
        first = fleet.invite_waves.get()
        second = []

        def send(invite):
            if not second:
                self.expire(fleet)
                EveFleetInviteWave.objects.update(finished_at=timezone.now())
                second.append(
                    send_wave(
                        fleet,
                        sent_by=self.strat,
                        user_ids=[self.outsider.id],
                    )
                )
            sent.append((invite.user_id, invite.wave_id))

        sent = []
        with patch("fleets.tasks._send_invite_dm", side_effect=send):
            send_fleet_invite_wave(first.id)
            send_fleet_invite_wave(second[0].id)
        self.assertEqual(
            sent,
            [(self.pilot.id, first.id), (self.outsider.id, second[0].id)],
        )

    def test_a_pilot_with_a_role_is_coming_and_stays(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        EveFleetRoleVolunteer.objects.create(
            eve_fleet=fleet,
            character_id=EveCharacter.objects.filter(user=self.pilot)
            .first()
            .character_id,
            character_name=self.name(self.pilot),
            role=EveFleetRoleVolunteer.ROLE_LOGI_ANCHOR,
        )
        self.assertEqual(self.status_of(fleet, self.pilot), "coming")
        self.assertEqual(self.expire(fleet), [])


class RepingTests(PilotsTestBase):
    def reping(self, fleet, ids=None, user=None):
        return self.post(fleet, "/invites/reping", {"invite_ids": ids}, user)

    def test_a_standard_fleets_fc_repings_those_picked_once_a_day(self):
        fleet = self.standard_fleet(created_by=self.fc)
        one, other = self.asked(fleet, self.pilot, self.outsider)
        response = self.reping(fleet, [one.id], self.fc)
        self.assertEqual(response.json(), {"pilots": 1})
        # Everyone: only who wasn't re-pinged yet.
        self.assertEqual(
            self.reping(fleet, None, self.fc).json(), {"pilots": 1}
        )
        other.refresh_from_db()
        self.assertIsNotNone(other.reminded_at)
        self.assertEqual(self.reping(fleet, None, self.fc).status_code, 429)
        row = next(
            r
            for r in self.tab(fleet, self.fc)["pilots"]
            if r["invite_id"] == one.id
        )
        self.assertIsNotNone(row["reping_at"])
        EveFleetInvite.objects.update(
            reminded_at=timezone.now() - STANDARD_REPING_COOLDOWN
        )
        self.assertEqual(
            self.reping(fleet, None, self.fc).json(), {"pilots": 2}
        )

    def test_a_standard_reping_leaves_out_who_stopped_invites(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        stop_fleet_invites(self.pilot)
        self.assertEqual(self.reping(fleet).json(), {"pilots": 0})

    def test_no_reping_once_it_started(self):
        fleet = self.standard_fleet()
        self.asked(fleet, self.pilot)
        fleet.status = "active"
        fleet.save()
        self.assertEqual(self.reping(fleet).status_code, 403)


class LikelyTests(PilotsTestBase):
    def test_the_share_still_silent_who_came_lowers_a_chance(self):
        users = [
            make_user(f"old{i}", perms=VIEW, character_name=f"Old {i}")
            for i in range(20)
        ]
        # Half answered within the hour and came. Of the ten who stayed
        # silent, one did.
        past = self.flew(*users[:11])
        past.status = "pending"
        past.save()
        self.asked(past, *users)
        past.status = "complete"
        past.save()
        sent = past.start_time - timedelta(days=5)
        EveFleetInvite.objects.update(sent_at=sent)
        EveFleetInvite.objects.filter(user__in=users[:10]).update(
            answer="in", answered_at=sent + timedelta(hours=1)
        )
        silence = compute_silence()
        self.assertEqual(silence[0], 1)
        self.assertAlmostEqual(silence[6], (1 / 10) / (11 / 20))
        self.assertEqual(silence_weight(silence, timedelta(hours=5)), 1)
        self.assertAlmostEqual(
            silence_weight(silence, timedelta(hours=90)), silence[72]
        )
        self.assertEqual(silence_weight({}, timedelta(hours=90)), 1)

    def test_a_card_adds_up_its_pending_pilots(self):
        fleet = self.standard_fleet()
        line = self.line(fleet, "Logistics", 5, types=[GUARDIAN])
        self.asked(fleet, self.pilot, self.outsider, ship=GUARDIAN)
        self.assertIsNone(
            self.tab(fleet)["seats"][0]["likely"], "nothing to go by yet"
        )
        CHANCES.store({low: 0.8 for low in GROUPS_FROM})
        SILENCE.store({0: 1, 6: 1, 12: 1, 24: 0.25, 48: 0.25, 72: 0.25})
        self.assertEqual(self.tab(fleet)["seats"][0]["likely"], 2)
        EveFleetInvite.objects.update(
            sent_at=timezone.now() - timedelta(hours=30)
        )
        self.assertEqual(self.tab(fleet)["seats"][0]["likely"], 0)
        self.assertEqual(self.tab(fleet)["seats"][0]["id"], line.id)

    def test_only_strategic_fcs_see_chances(self):
        fleet = self.standard_fleet(created_by=self.fc)
        self.line(fleet, "Logistics", 5, types=[GUARDIAN])
        self.asked(fleet, self.pilot, ship=GUARDIAN)
        CHANCES.store({low: 0.8 for low in GROUPS_FROM})
        seat = self.tab(fleet, self.fc)["seats"][0]
        self.assertEqual((seat["pending"], seat["likely"]), (1, None))
