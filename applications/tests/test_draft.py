import json
import os
from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase

from ai.contracts import ChatError, ChatReply
from applications.models import Application
from applications.review_schema import REVIEW_RESPONSE_FORMAT


FIELD_LIMITS = {
    "title": (5, 80),
    "relevance": (50, 1500),
    "problem": (50, 1500),
    "goal": (50, 1000),
    "tasks": (50, 1500),
    "result": (50, 1000),
}


def valid_fields():
    return {field: field.ljust(minimum, "я") for field, (minimum, _) in FIELD_LIMITS.items()}


def model_reply(content):
    envelope = {"choices": [{"message": {"content": content}}]}
    return ChatReply(content=content, raw_response=json.dumps(envelope))


class DraftAndReviewTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "AI_MODEL": "test-model",
            "AI_BASE_URL": "https://test.invalid/v1",
            "AI_API_KEY": "test-key",
        }))
        factory = self.enterContext(patch("applications.reviews.get_chat_client"))
        self.complete = factory.return_value.complete
        no_issues = {name: {"status": "ok", "issues": []} for name in FIELD_LIMITS}
        self.complete.return_value = model_reply(json.dumps({"fields": no_issues}))

    def review(self, fields, key=None, browser=None, **headers):
        return (browser or self.client).post(
            "/api/review/", fields, content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=str(key or uuid4()), **headers,
        )

    def test_reading_form_and_editing_locally_leave_no_draft(self):
        for _ in range(2):
            self.assertEqual(self.client.get("/api/draft/").json(), {"application": None})
        response = self.client.patch("/api/draft/", {"title": "текст"}, content_type="application/json")
        self.assertEqual(response.status_code, 405)
        self.assertFalse(Application.objects.exists())
        self.complete.assert_not_called()

    def test_cancel_removes_owned_draft_and_resets_review_count(self):
        self.assertEqual(self.review(valid_fields()).status_code, 200)
        application = Application.objects.get()
        url = f"/api/draft/{application.pk}/cancel/"
        self.assertEqual(Client().post(url).status_code, 200)
        self.assertTrue(Application.objects.filter(pk=application.pk).exists())
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertFalse(Application.objects.filter(pk=application.pk).exists())
        self.assertFalse(application.llm_calls.exists())
        self.assertEqual(self.client.get("/api/draft/").json(), {"application": None})
        self.assertEqual(self.review(valid_fields()).json()["used_checks"], 1)

    def test_cancel_preserves_submitted_application(self):
        self.assertEqual(self.review(valid_fields()).status_code, 200)
        application = Application.objects.get()
        application.status = Application.Status.SUBMITTED_BY_AUTHOR
        application.save(update_fields=["status"])
        response = self.client.post(f"/api/draft/{application.pk}/cancel/")
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Application.objects.filter(pk=application.pk).exists())

    def test_invalid_review_reports_all_field_errors_without_saving(self):
        for fields in ({}, dict.fromkeys(FIELD_LIMITS, " ")):
            with self.subTest(fields=fields):
                response = self.review(fields)
                self.assertEqual(response.status_code, 400)
                errors = response.json()["errors"]
                self.assertEqual(set(errors), set(FIELD_LIMITS))
                self.assertTrue(all(isinstance(messages, list) and messages for messages in errors.values()))
        for name, (minimum, maximum) in FIELD_LIMITS.items():
            for value in (None, 7, "я" * (minimum - 1), "я" * (maximum + 1)):
                with self.subTest(field=name, value_type=type(value).__name__):
                    response = self.review({**valid_fields(), name: value})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(name, response.json()["errors"])
        self.assertFalse(Application.objects.exists())
        self.complete.assert_not_called()

    def test_first_valid_review_saves_normalized_fields_for_its_session(self):
        fields = valid_fields()
        response = self.review({**fields, "title": f"  {fields['title']}  "})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["used_checks"], 1)
        self.complete.assert_called_once()
        self.assertEqual(self.complete.call_args.kwargs["response_format"], REVIEW_RESPONSE_FORMAT)
        _, user_message = self.complete.call_args.args[0]
        payload = user_message["content"].removeprefix("<application_data>").removesuffix("</application_data>")
        self.assertEqual(json.loads(payload), {"fields": fields})
        application = Application.objects.get()
        self.assertEqual(application.llm_calls.get().request["response_format"], REVIEW_RESPONSE_FORMAT)
        self.assertEqual(self.client.get("/api/draft/").json()["application"], {
            "id": application.pk, "status": "draft", "fields": fields,
        })
        self.assertEqual(Client().get("/api/draft/").json(), {"application": None})

    def test_replay_from_another_tab_does_not_spend_a_check(self):
        fields = valid_fields()
        key = uuid4()
        first = self.review(fields, key)
        self.assertEqual(first.status_code, 200, first.content)
        tab = Client()
        tab.cookies.update(self.client.cookies)
        replay = self.review(fields, key, tab)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json(), first.json())
        self.complete.assert_called_once()
        self.assertEqual(Application.objects.count(), 1)

    def test_failed_provider_call_saves_fields_and_does_not_spend_a_check(self):
        fields = valid_fields()
        self.complete.side_effect = [ChatError("Ошибка сервиса"), self.complete.return_value]
        failed = self.review(fields)
        self.assertEqual(failed.status_code, 502, failed.content)
        self.assertEqual(self.client.get("/api/draft/").json()["application"]["fields"], fields)
        retry = self.review(fields)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json()["used_checks"], 1)
        self.assertEqual(self.complete.call_count, 2)
        self.assertEqual(Application.objects.count(), 1)

    def test_invalid_model_output_does_not_spend_a_check(self):
        fields = valid_fields()
        self.complete.side_effect = [model_reply("{}"), self.complete.return_value]
        failed = self.review(fields)
        self.assertEqual(failed.status_code, 502, failed.content)
        retry = self.review(fields)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json()["used_checks"], 1)

    def test_browser_uses_csrf_cookie_from_empty_draft(self):
        browser = Client(enforce_csrf_checks=True)
        browser.get("/api/draft/")
        denied = self.review(valid_fields(), browser=browser)
        self.assertEqual(denied.status_code, 403)
        self.complete.assert_not_called()
        accepted = self.review(
            valid_fields(), browser=browser, HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(accepted.status_code, 200, accepted.content)

    def test_invalid_second_review_preserves_saved_text(self):
        fields = valid_fields()
        accepted = self.review(fields)
        self.assertEqual(accepted.status_code, 200, accepted.content)
        rejected = self.review({**fields, "goal": " "})
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(self.client.get("/api/draft/").json()["application"]["fields"], fields)
        self.complete.assert_called_once()

    def test_reusing_key_for_other_text_preserves_original_review(self):
        fields = valid_fields()
        key = uuid4()
        original = self.review(fields, key)
        self.assertEqual(original.status_code, 200, original.content)
        conflicting = self.review({**fields, "title": "Изменённый проект"}, key)
        self.assertEqual(conflicting.status_code, 409)
        self.assertEqual(self.client.get("/api/draft/").json()["application"]["fields"], fields)
        self.complete.assert_called_once()

    def test_only_three_successful_reviews_are_allowed(self):
        fields = valid_fields()
        for attempt in range(1, 4):
            response = self.review({**fields, "title": f"Проект {attempt}"})
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["used_checks"], attempt)
        exhausted = self.review({**fields, "title": "Четвёртый вариант"})
        self.assertEqual(exhausted.status_code, 409)
        self.assertEqual(self.complete.call_count, 3)

    def test_duplicate_while_provider_is_running_returns_same_operation(self):
        fields = valid_fields()
        key = uuid4()
        self.client.get("/api/draft/")
        second_tab = Client()
        second_tab.cookies.update(self.client.cookies)
        replay_states = []

        def complete_while_other_tab_retries(messages, *, response_format):
            replay = self.review(fields, key, second_tab)
            self.assertEqual(replay.status_code, 202, replay.content)
            replay_states.append(replay.json())
            return self.complete.return_value

        self.complete.side_effect = complete_while_other_tab_retries
        completed = self.review(fields, key)
        self.assertEqual(completed.status_code, 200, completed.content)
        self.assertEqual(replay_states[0]["id"], completed.json()["id"])
        self.assertEqual(replay_states[0]["used_checks"], 0)
        self.assertEqual(completed.json()["used_checks"], 1)
        self.complete.assert_called_once()
