from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from .forms import json_object, validated_fields
from .profile_catalog import PROFILE_IDS, faculties
from .profile_matching import run_profile_match
from .submissions import submit_application
from .views import owner_session_key, parse_operation_key


@require_GET
def profile_catalog(request):
    return JsonResponse({"faculties": faculties()})


def json_content_type_error():
    return JsonResponse({"errors": {"__all__": ["Ожидался application/json."]}}, status=415)


@require_POST
def match_profiles(request):
    if request.content_type != "application/json":
        return json_content_type_error()
    try:
        fields = validated_fields(json_object(request.body))
        operation_key = parse_operation_key(request)
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)
    result, status = run_profile_match(owner_session_key(request), fields, operation_key)
    return JsonResponse(result, status=status)


def submission_values(body):
    payload = json_object(body)
    if payload.keys() != {"application_id", "match_id", "fields", "selected_profile_ids"}:
        raise ValidationError({"__all__": ["Передайте заявку, текст, выбранные направления и номер подбора или null."]})

    for name in ("application_id", "match_id"):
        value = payload[name]
        if name == "match_id" and value is None:
            continue
        if type(value) is not int or not 0 < value < 2**63:
            raise ValidationError({name: ["Ожидался положительный целый идентификатор."]})

    ids = payload["selected_profile_ids"]
    if not isinstance(ids, list) or any(type(value) is not int or value not in PROFILE_IDS for value in ids):
        raise ValidationError({"selected_profile_ids": ["Переданы неизвестные номера направлений."]})
    if not ids:
        raise ValidationError({"__all__": ["Выберите хотя бы одно направление."]})
    if len(set(ids)) != len(ids):
        raise ValidationError({"selected_profile_ids": ["Номера направлений должны быть уникальными."]})

    return payload["application_id"], payload["match_id"], validated_fields(payload["fields"]), sorted(ids)


@require_POST
def submit(request):
    if request.content_type != "application/json":
        return json_content_type_error()
    try:
        values = submission_values(request.body)
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)
    result, status = submit_application(owner_session_key(request), *values)
    return JsonResponse(result, status=status)
