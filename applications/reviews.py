from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from ai.configuration import get_chat_client, provider_name, required_setting

from .llm_operations import OPERATION_HTTP_STATUS, Status, complete_call, expire_running_calls
from .models import Application
from .prompts import PromptTexts
from .review_content import parse_review, review_messages, saved_review
from .review_models import ReviewCall
from .review_schema import REVIEW_RESPONSE_FORMAT


REVIEW_LIMIT = 3


def review_calls(application):
    return application.llm_calls.filter(stage="review")


def call_state(call):
    used = review_calls(call.application).filter(status=Status.SUCCESS).count()
    current_fields = call.application.fields
    stale = current_fields != call.application_fields
    review = saved_review(call) if call.status == Status.SUCCESS else None
    approved = bool(review) and all(field["status"] == "ok" for field in review["fields"].values())
    return {
        "id": call.pk,
        "status": call.status,
        "operation_key": str(call.operation_key),
        "used_checks": used,
        "stale": stale,
        "can_proceed": used >= REVIEW_LIMIT or (approved and not stale),
        "review": review,
        "reviewed_fields": call.application_fields if review else None,
        "error": call.error,
    }


def latest_review_state(application):
    call = review_calls(application).filter(status=Status.SUCCESS).order_by("-finished_at").first()
    return call_state(call) if call else None


def existing_operation(calls, fields, operation_key):
    prior = calls.filter(operation_key=operation_key).first() if operation_key else None
    active = prior or calls.filter(status=Status.RUNNING).first()
    if not active and operation_key is None:
        latest = calls.filter(status=Status.SUCCESS).order_by("-finished_at").first()
        if latest and latest.application_fields == fields:
            active = latest
    if not active:
        return None
    if active.application_fields != fields:
        return {"error": "Идёт другая проверка или ключ уже использован для другого текста."}, 409
    return call_state(active), OPERATION_HTTP_STATUS[active.status]


def can_match_profiles(application, fields):
    review = latest_review_state(application)
    return review and review["can_proceed"] and (
        review["used_checks"] >= REVIEW_LIMIT or fields == application.fields
    )


def run_review(session_key, fields, operation_key=None):
    with transaction.atomic():
        application, created = Application.objects.get_or_create(
            session_key=session_key, status=Application.Status.DRAFT, defaults=fields
        )
        expire_running_calls(application)
        calls = review_calls(application)
        existing = existing_operation(calls, fields, operation_key)
        if existing:
            return existing
        successful = calls.filter(status=Status.SUCCESS)
        if successful.count() >= REVIEW_LIMIT:
            return {"error": "Использованы все три проверки.", "used_checks": REVIEW_LIMIT}, 409
        if application.llm_calls.filter(stage="profile_matcher", status=Status.RUNNING).exists():
            return {"error": "Выполняется подбор направлений."}, 409
        if not created:
            application.update_fields(fields)
        try:
            client = get_chat_client()
            model = required_setting("AI_MODEL")
            provider = provider_name()
        except ImproperlyConfigured as error:
            return {"error": str(error)}, 503

        previous = successful.order_by("-finished_at").first()
        messages = review_messages(PromptTexts.objects.get(pk=1).review, fields, previous)
        call = ReviewCall.objects.create(
            application=application,
            stage="review",
            operation_key=operation_key or uuid4(),
            model=model,
            provider=provider,
            application_fields=fields,
            request={
                "model": model,
                "messages": messages,
                "response_format": REVIEW_RESPONSE_FORMAT,
            },
        )
    complete_call(call, client, parse_review, "ИИ-сервис вернул некорректный формат рекомендаций.")
    return call_state(call), OPERATION_HTTP_STATUS[call.status]
