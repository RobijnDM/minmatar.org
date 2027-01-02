"""Must have: the switch on a doctrine, its review, history and restore
(docs/fittings.md, "Must have")."""

from fittings.endpoints.doctrines.get_doctrine import make_doctrine_response
from fittings.helpers.change_request_display import (
    format_doctrine_change_request_html,
)
from fittings.helpers.history import doctrine_payload_from_revision
from fittings.models import (
    DOCTRINE_TYPE_NON_STRATEGIC,
    ChangeRevision,
    EveDoctrine,
    EveDoctrineChangeRequest,
)
from fittings.test_doctrine_variants import ChangeTestBase


class MustHaveTests(ChangeTestBase):
    def latest_request(self):
        return EveDoctrineChangeRequest.objects.latest("pk")

    def mark(self, on=True):
        EveDoctrine.objects.filter(pk=self.doctrine.pk).update(must_have=on)
        self.doctrine.refresh_from_db()

    def test_off_until_someone_turns_it_on(self):
        self.assertFalse(make_doctrine_response(self.doctrine, None).must_have)
        self.mark()
        self.assertTrue(make_doctrine_response(self.doctrine, None).must_have)

    def test_turning_it_on_waits_for_review(self):
        response = self.propose(must_have=True)
        self.assertEqual(200, response.status_code, response.content)
        self.doctrine.refresh_from_db()
        self.assertFalse(self.doctrine.must_have)
        rows = {
            row["field"]: row for row in response.json()["request"]["diffs"]
        }
        self.assertEqual("Must have", rows["must_have"]["label"])
        change = self.latest_request()
        self.assertIn("Must have", format_doctrine_change_request_html(change))

        self.approve(change)
        self.assertTrue(self.doctrine.must_have)

    def test_turning_it_off(self):
        self.mark()
        self.assertEqual(200, self.propose(must_have=False).status_code)
        self.approve(self.latest_request())
        self.assertFalse(self.doctrine.must_have)

    def test_an_edit_that_says_nothing_about_it_keeps_it(self):
        self.mark()
        self.assertEqual(200, self.propose(description="new").status_code)
        self.approve(self.latest_request())
        self.assertEqual("new", self.doctrine.description)
        self.assertTrue(self.doctrine.must_have)

    def test_an_edit_waiting_while_it_is_turned_on_keeps_it(self):
        # The form always says how the switch stood.
        self.propose(description="new", must_have=False)
        self.mark()
        self.approve(self.latest_request())
        self.assertTrue(self.doctrine.must_have)

    def test_history_restores_the_version_before(self):
        self.propose(must_have=True)
        self.approve(self.latest_request())
        after, before = ChangeRevision.objects.filter(
            kind="doctrine", object_id=self.doctrine.pk
        ).order_by("-pk")[:2]
        payload = doctrine_payload_from_revision(self.doctrine, before)
        self.assertFalse(payload["must_have"])
        payload = doctrine_payload_from_revision(self.doctrine, after)
        self.assertTrue(payload["must_have"])

    def test_a_version_from_before_it_was_kept_leaves_it(self):
        self.mark()
        revision = ChangeRevision(
            snapshot={
                "name": "Typhoons",
                "type": DOCTRINE_TYPE_NON_STRATEGIC,
                "description": "",
                "composition": {},
            }
        )
        payload = doctrine_payload_from_revision(self.doctrine, revision)
        self.assertTrue(payload["must_have"])

    def test_an_admin_creates_one_marked(self):
        admin = self.superuser_named("boss")
        body = {
            "name": "Torpfields",
            "type": DOCTRINE_TYPE_NON_STRATEGIC,
            "description": "",
            "composition": {},
            "must_have": True,
        }
        response = self._post("doctrines/admin", body, user=admin)
        self.assertEqual(200, response.status_code, response.content)
        created = EveDoctrine.objects.get(name="Torpfields")
        self.assertTrue(created.must_have)
