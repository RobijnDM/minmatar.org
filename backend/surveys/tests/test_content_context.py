"""The recent fleets a survey names are ones that have flown."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.utils import timezone

from app.test import TestCase
from fleets.tests import (
    disconnect_fleet_signals,
    make_test_fleet,
    setup_fleet_reference_data,
)
from learning.models import Learning
from surveys.definitions.modules import CORP_BLOCK
from surveys.helpers.content import (
    TRAINING_GUIDE_SLUGS,
    content_bracket_context,
)


class RecentFleetsTestCase(TestCase):
    def setUp(self):
        super().setUp()
        disconnect_fleet_signals()
        setup_fleet_reference_data()
        self.fc = User.objects.create(username="fc")
        now = timezone.now()
        self.flown = make_test_fleet("Flown", self.fc, now - timedelta(days=2))
        self.ahead = make_test_fleet("Ahead", self.fc, now + timedelta(days=2))
        self.cancelled = make_test_fleet(
            "Cancelled", self.fc, now - timedelta(days=3)
        )
        self.cancelled.status = "cancelled"
        self.cancelled.save(update_fields=["status"])

    def test_only_fleets_that_started_and_were_not_cancelled(self):
        context = content_bracket_context("training")
        titles = [row["title"] for row in context["recent_fleets"]]
        self.assertEqual(len(titles), 1)
        self.assertEqual(
            [row["objective"] for row in context["recent_fleets"]], ["Flown"]
        )


class TrainingGuidesTestCase(TestCase):
    def test_training_lists_the_fleet_role_guides(self):
        resources = content_bracket_context("training")["resources"]
        self.assertEqual(len(resources), len(TRAINING_GUIDE_SLUGS))
        self.assertEqual(
            resources[0],
            {
                "title": "Capacitor Warfare Guide",
                "url": "/learning/guides/capacitor-warfare-guide/",
            },
        )

    def test_an_unpublished_guide_is_left_out(self):
        Learning.objects.filter(slug="damage-guide").update(published=False)
        titles = [
            row["title"]
            for row in content_bracket_context("training")["resources"]
        ]
        self.assertNotIn("Damage Guide", titles)
        self.assertEqual(len(titles), len(TRAINING_GUIDE_SLUGS) - 1)

    def test_other_brackets_have_no_guides(self):
        for bracket in ("strategic", "non_strategic"):
            self.assertEqual(content_bracket_context(bracket)["resources"], [])


class CorporationPrivacyTestCase(TestCase):
    def test_says_managers_see_names_with_written_answers(self):
        self.assertIn("Survey managers see your name", CORP_BLOCK.description)
        self.assertNotIn("never attributed", CORP_BLOCK.description)
