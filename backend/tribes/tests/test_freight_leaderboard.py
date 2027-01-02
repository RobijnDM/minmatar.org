"""The 30-day hauling leaderboard on the freight group's Activity tab."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from app.test import TestCase
from app.testing import auth_headers
from eveonline.models import EveCharacter, EveCorporation, EvePlayer
from freight.models import (
    FREIGHT_CONTRACT_TYPE,
    FREIGHT_CORPORATION_ID,
    FreightContract,
)
from tribes import tasks as tribe_tasks
from tribes.models import Tribe, TribeGroup
from tribes.reports.period import parse_period
from tribes.reports.queries.common import period_window
from tribes.reports.queries.freight import run_freight_report
from tribes.reports.types import ReportScope
from tribes.tests.test_hub_endpoints import _grant_alliance_perm


class HaulingData(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        tribe = Tribe.objects.create(name="Supply", slug="supply-haul")
        self.group = TribeGroup.objects.create(
            tribe=tribe, name="Freighters", code="supply.freighters"
        )
        self.corp = EveCorporation.objects.create(
            corporation_id=FREIGHT_CORPORATION_ID, name="Freight Corp"
        )
        self.contract_id = 0

    def _character(self, character_id, name, user=None):
        return EveCharacter.objects.create(
            character_id=character_id, character_name=name, user=user
        )

    def _pilot(self, character_id, name):
        """A user with a main."""
        user = User.objects.create(username=name)
        main = self._character(character_id, name, user)
        EvePlayer.objects.create(
            user=user, nickname=name, primary_character=main
        )
        return user

    def _contract(self, acceptor_id, reward=100, **fields):
        self.contract_id += 1
        values = {
            "corporation": self.corp,
            "type": FREIGHT_CONTRACT_TYPE,
            "assignee_id": FREIGHT_CORPORATION_ID,
            "status": "finished",
            "issuer_id": 99999,
            "acceptor_id": acceptor_id,
            "reward": reward,
            "date_completed": timezone.now() - timedelta(days=1),
        }
        return FreightContract.objects.create(
            contract_id=self.contract_id, **(values | fields)
        )


class FreightLeaderboardTestCase(HaulingData):
    def _rows(self):
        rows, _, _ = run_freight_report(
            self.group, parse_period("30d"), ReportScope.PROGRAM, {}
        )
        return [
            (
                row["primary_character_name"],
                row["contracts_completed"],
                row["isk_rewards"],
            )
            for row in rows
        ]

    def test_thirty_days_by_completion_date(self):
        self._pilot(1, "Auga")
        start, _ = period_window(parse_period("30d"))
        self._contract(1, reward=5, date_completed=start)
        self._contract(
            1, reward=7, date_completed=start - timedelta(seconds=1)
        )
        # Issued long before, delivered inside the window: counts.
        self._contract(1, reward=11, date_issued=start - timedelta(days=9))
        self.assertEqual(self._rows(), [("Auga", 2, 16.0)])

    def test_only_finished_freight_contracts_count(self):
        self._pilot(1, "Auga")
        self._contract(1, reward=5)
        for status in ("outstanding", "in_progress", "failed", "deleted"):
            self._contract(1, status=status)
        self._contract(1, type="item_exchange")
        self._contract(1, assignee_id=1234)
        self.assertEqual(self._rows(), [("Auga", 1, 5.0)])

    def test_alts_roll_up_to_the_main_with_isk_totals(self):
        user = self._pilot(1, "Auga")
        self._character(2, "Auga Alt", user)
        self._contract(1, reward=1_000_000)
        self._contract(2, reward=2_500_000)
        self._contract(2, reward=None)
        self.assertEqual(self._rows(), [("Auga", 3, 3_500_000.0)])

    def test_pilots_without_a_main(self):
        # An account with no main: its characters still share one row.
        user = User.objects.create(username="nomain")
        self._character(11, "Bee", user)
        self._character(10, "Ayy", user)
        self._contract(11, reward=1)
        self._contract(10, reward=2)
        # A character on the site with no account.
        self._character(20, "Loner")
        self._contract(20, reward=4)
        # A character the site doesn't know at all.
        self._contract(30, reward=8)
        self.assertEqual(
            self._rows(), [("Ayy", 2, 3.0), ("", 1, 8.0), ("Loner", 1, 4.0)]
        )

    def test_corporation_and_missing_acceptors_are_not_pilots(self):
        self._contract(FREIGHT_CORPORATION_ID)
        self._contract(None)
        self._contract(0)
        self.assertEqual(self._rows(), [])

    def test_ranks_by_contracts_then_isk_then_name(self):
        for character_id, name in ((1, "Cee"), (2, "Bee"), (3, "Aye")):
            self._pilot(character_id, name)
        self._pilot(4, "Dee")
        for character_id, reward in (
            (1, 1),
            (1, 1),
            (2, 50),
            (3, 50),
            (4, 90),
        ):
            self._contract(character_id, reward=reward)
        self.assertEqual(
            [name for name, _, _ in self._rows()],
            ["Cee", "Dee", "Aye", "Bee"],
        )


class FreightLeaderboardShowcaseTestCase(HaulingData):
    """What the Activity tab reads: names only for roster viewers."""

    def setUp(self):
        super().setUp()
        self._pilot(1, "Auga")
        self._contract(1, reward=250)
        tribe_tasks.refresh_tribe_group_showcase(self.group.pk)
        self.url = (
            f"/api/tribes/{self.group.tribe_id}/groups/{self.group.pk}"
            "/showcase"
        )

    def _contributors(self, user=None):
        response = Client().get(
            self.url, **(auth_headers(user) if user else {})
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["contributors"]

    def test_roster_viewer_sees_the_leaderboard(self):
        viewer = User.objects.create(username="viewer")
        _grant_alliance_perm(viewer)
        [row] = self._contributors(viewer)
        self.assertEqual(row["character_id"], 1)
        self.assertEqual(row["character_name"], "Auga")
        self.assertEqual(
            row["values"], {"contracts_completed": 1, "isk_rewards": 250.0}
        )

    def test_viewers_without_access_get_no_names(self):
        self.assertEqual(self._contributors(), [])
        outsider = User.objects.create(username="outsider")
        self.assertEqual(self._contributors(outsider), [])

    def test_hidden_roster_hides_the_leaderboard_from_non_members(self):
        self.group.roster_hidden = True
        self.group.save(update_fields=["roster_hidden"])
        viewer = User.objects.create(username="viewer")
        _grant_alliance_perm(viewer)
        self.assertEqual(self._contributors(viewer), [])
