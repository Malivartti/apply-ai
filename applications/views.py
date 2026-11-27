from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .forms import json_object, validated_fields
from .llm_operations import Status, expire_running_calls
from .models import Application
from .profile_matching import latest_match, match_state
from .reviews import latest_review_state, run_review


def owner_session_key(request):
    request.session.setdefault("draft_owner", True)
    if request.session.session_key is None:
        request.session.create()
    return request.session.session_key


@require_GET
@ensure_csrf_cookie
def draft(request):
    application = Application.objects.filter(
        session_key=owner_session_key(request), status=Application.Status.DRAFT
    ).first()
    if application is None:
        return JsonResponse({"application": None})
    match = latest_match(application, application.fields)
    return JsonResponse({
        "application": application.as_draft(),
        "review": latest_review_state(application),
        "profile_match": match_state(match) if match else None,
    })


@require_POST
@transaction.atomic
def cancel_draft(request, application_id):
    if not 0 < application_id < 2**63:
        return JsonResponse({"error": "Некорректный номер заявки."}, status=400)

    application = Application.objects.filter(
        pk=application_id, session_key=owner_session_key(request)
    ).first()
    if application is None:
        return JsonResponse({"application": None})
    if application.status != Application.Status.DRAFT:
        return JsonResponse({"error": "Заявка уже отправлена."}, status=409)

    expire_running_calls(application)
    if application.llm_calls.filter(status=Status.RUNNING).exists():
        return JsonResponse({"error": "Дождитесь завершения проверки или подбора."}, status=409)

    application.delete()
    return JsonResponse({"application": None})


@require_POST
def review(request):
    if request.content_type != "application/json":
        return JsonResponse({"errors": {"__all__": ["Ожидался application/json."]}}, status=415)
    try:
        fields = validated_fields(json_object(request.body))
        operation_key = parse_operation_key(request)
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)

    session_key = owner_session_key(request)
    result, status = run_review(session_key, fields, operation_key)
    response = JsonResponse(result, status=status)
    if status >= 500 and request.COOKIES.get(settings.SESSION_COOKIE_NAME) != session_key:
        set_owner_cookie(request, response)
    return response


def parse_operation_key(request):
    key = request.headers.get("Idempotency-Key")
    if key is None:
        return None
    try:
        return str(UUID(key))
    except ValueError as error:
        raise ValidationError({"__all__": ["Idempotency-Key должен быть UUID."]}) from error


def set_owner_cookie(request, response):
    session = request.session
    max_age = None if session.get_expire_at_browser_close() else session.get_expiry_age()
    response.set_cookie(
        settings.SESSION_COOKIE_NAME, session.session_key, max_age=max_age,
        path=settings.SESSION_COOKIE_PATH, domain=settings.SESSION_COOKIE_DOMAIN,
        secure=settings.SESSION_COOKIE_SECURE, httponly=settings.SESSION_COOKIE_HTTPONLY,
        samesite=settings.SESSION_COOKIE_SAMESITE,
    )
