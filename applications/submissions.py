from django.db import transaction
from django.utils import timezone

from .llm_operations import Status, expire_running_calls
from .models import Application
from .profile_matching import latest_match
from .reviews import can_match_profiles


def submission_state(application):
    return {
        "application": {
            **application.as_draft(),
            "selected_profile_ids": application.selected_profile_ids,
            "submitted_at": application.submitted_at,
        }
    }


@transaction.atomic
def submit_application(session_key, application_id, match_id, fields, selected_profile_ids):
    application = Application.objects.filter(pk=application_id, session_key=session_key).first()
    if application is None:
        return {"error": "Заявка не найдена."}, 404

    if application.status == Application.Status.SUBMITTED_BY_AUTHOR:
        if application.fields == fields and application.selected_profile_ids == selected_profile_ids:
            return submission_state(application), 200
        return {"error": "Заявка уже отправлена."}, 409

    if not can_match_profiles(application, fields):
        return {"error": "Требуется проверка текущего текста заявки."}, 409

    if match_id is not None:
        match = latest_match(application, fields)
        if match is None or match.pk != match_id:
            return {"error": "Подбор относится к другой версии заявки."}, 409

    expire_running_calls(application)
    if application.llm_calls.filter(status=Status.RUNNING).exists():
        return {"error": "Дождитесь завершения проверки или подбора."}, 409

    for name, value in fields.items():
        setattr(application, name, value)
    application.status = Application.Status.SUBMITTED_BY_AUTHOR
    application.selected_profile_ids = selected_profile_ids
    application.submitted_at = timezone.now()
    application.save(update_fields=[*fields, "status", "selected_profile_ids", "submitted_at", "updated_at"])
    return submission_state(application), 200
