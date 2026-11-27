import json
from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase

from applications.models import Application

from .test_draft import model_reply, valid_fields


class SubmissionTests(TestCase):
    def setUp(self):
        self.fields = valid_fields()
        for module in ("reviews", "profile_matching"):
            self.enterContext(patch(f"applications.{module}.required_setting", return_value="test-model"))
            self.enterContext(patch(f"applications.{module}.provider_name", return_value="test-provider"))
        review_factory = self.enterContext(patch("applications.reviews.get_chat_client"))
        self.review_complete = review_factory.return_value.complete
        self.review_content = {
            "fields": {name: {"status": "ok", "issues": []} for name in self.fields}
        }
        match_factory = self.enterContext(patch("applications.profile_matching.get_chat_client"))
        self.match_complete = match_factory.return_value.complete
        self.match_complete.return_value = model_reply('{"profile_ids": [3, 1]}')

    def post(self, path, values, browser=None, key=None):
        return (browser or self.client).post(
            f"/api/{path}/", values, content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),
        )

    def review(self, fields):
        self.review_complete.return_value = model_reply(json.dumps(self.review_content))
        response = self.post("review", fields)
        self.assertEqual(response.status_code, 200, response.content)
        return response

    def match(self, fields=None, **kwargs):
        return self.post("profile-matcher", self.fields if fields is None else fields, **kwargs)

    def payload(self, match, fields=None, ids=None):
        return {
            "application_id": Application.objects.get().pk,
            "match_id": match.json()["id"],
            "fields": self.fields if fields is None else fields,
            "selected_profile_ids": [60, 3] if ids is None else ids,
        }

    def test_catalog_groups_all_profiles(self):
        faculties = self.client.get("/api/profiles/").json()["faculties"]
        ids = [profile["id"] for faculty in faculties for profile in faculty["profiles"]]
        self.assertEqual(len(faculties), 9)
        self.assertEqual(sorted(ids), list(range(1, 61)))

    def test_match_requires_current_review_and_is_restored(self):
        self.assertEqual(self.match().status_code, 409)
        self.assertFalse(Application.objects.exists())
        self.review(self.fields)
        changed = {**self.fields, "title": "Другой проект"}
        self.assertEqual(self.match(changed).status_code, 409)
        self.assertEqual(self.match({}).status_code, 400)
        matched = self.match()
        self.assertEqual(matched.status_code, 200, matched.content)
        self.assertEqual(matched.json()["recommended_profile_ids"], [1, 3])
        self.assertEqual(self.match().json(), matched.json())
        self.assertEqual(self.client.get("/api/draft/").json()["profile_match"], matched.json())
        self.match_complete.assert_called_once()
        response_format = self.match_complete.call_args.kwargs["response_format"]
        self.assertTrue(response_format["json_schema"]["strict"])
        self.assertEqual(response_format["json_schema"]["schema"]["required"], ["profile_ids"])
        self.assertEqual(Application.objects.get().llm_calls.filter(stage="review").count(), 1)

    def test_reads_legacy_match_from_draft(self):
        self.review(self.fields)
        self.assertEqual(self.match().status_code, 200)
        call = Application.objects.get().llm_calls.get(stage="profile_matcher")
        call.request.pop("response_format")
        call.response = model_reply("[3,1]").raw_response
        call.save(update_fields=["request", "response"])
        match = self.client.get("/api/draft/").json()["profile_match"]
        self.assertEqual(match["recommended_profile_ids"], [1, 3])

    def test_invalid_match_is_logged_and_retry_can_return_empty_list(self):
        self.review(self.fields)
        self.match_complete.side_effect = [model_reply('{"profile_ids": [61]}'), model_reply('{"profile_ids": []}')]
        failed = self.match()
        self.assertEqual(failed.status_code, 502, failed.content)
        call = Application.objects.get().llm_calls.get(stage="profile_matcher")
        self.assertIn("[61]", call.response)
        self.assertIsNone(self.client.get("/api/draft/").json()["profile_match"])
        matched = self.match()
        self.assertEqual(matched.json()["recommended_profile_ids"], [])
        rejected = self.post("submit", self.payload(matched, ids=[]))
        self.assertEqual(rejected.status_code, 400, rejected.content)
        self.assertEqual(Application.objects.get().status, Application.Status.DRAFT)
        sent = self.post("submit", self.payload(matched, ids=[3]))
        self.assertEqual(sent.status_code, 200, sent.content)

    def test_after_three_blocking_reviews_changed_text_can_be_matched(self):
        self.review_content["fields"]["goal"] = {
            "status": "needs_work",
            "issues": [{
                "criterion": "Проверяемость", "severity": "blocking",
                "comment": "Уточните цель.", "hint": "Добавьте критерий.", "related_field": "",
            }],
        }
        for attempt in range(3):
            self.review({**self.fields, "title": f"Проект {attempt}"})
            if attempt < 2:
                self.assertEqual(self.match().status_code, 409)
        matched = self.match()
        self.assertEqual(matched.status_code, 200, matched.content)
        self.assertEqual(Application.objects.get().fields, self.fields)

    def test_submission_is_scoped_to_session_and_idempotent(self):
        self.review(self.fields)
        matched = self.match()
        payload = self.payload(matched)
        self.assertEqual(self.post("submit", payload, Client()).status_code, 404)
        self.assertEqual(self.post("submit", {**payload, "selected_profile_ids": [61]}).status_code, 400)
        self.assertEqual(self.post("submit", {**payload, "fields": {**self.fields, "title": "Другой проект"}}).status_code, 409)
        sent = self.post("submit", payload)
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertEqual(sent.json()["application"]["status"], "submitted_by_author")
        self.assertEqual(sent.json()["application"]["selected_profile_ids"], [3, 60])
        self.assertTrue(sent.json()["application"]["submitted_at"])
        self.assertEqual(self.post("submit", payload).json(), sent.json())
        self.assertEqual(self.post("submit", {**payload, "selected_profile_ids": [1]}).status_code, 409)
        self.assertIsNone(self.client.get("/api/draft/").json()["application"])

    def test_manual_selection_can_be_submitted_after_review_without_matching(self):
        self.review(self.fields)
        application = Application.objects.get()
        payload = {
            "application_id": application.pk,
            "match_id": None,
            "fields": {**self.fields, "title": "Изменённый проект"},
            "selected_profile_ids": [3],
        }
        self.assertEqual(self.post("submit", payload).status_code, 409)
        payload["fields"] = self.fields
        sent = self.post("submit", payload)
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertEqual(sent.json()["application"]["selected_profile_ids"], [3])
        self.match_complete.assert_not_called()

    def test_pending_match_is_reused_and_blocks_text_changes(self):
        self.review(self.fields)
        key = uuid4()

        def model_completion(messages, *, response_format):
            replay = self.match(key=key)
            self.assertEqual(replay.status_code, 202)
            changed = {**self.fields, "title": "Другой проект"}
            self.assertEqual(self.post("review", changed).status_code, 409)
            self.assertEqual(self.post("submit", self.payload(replay)).status_code, 409)
            return self.match_complete.return_value

        self.match_complete.side_effect = model_completion
        matched = self.match(key=key)
        self.assertEqual(matched.status_code, 200, matched.content)
        self.match_complete.assert_called_once()
