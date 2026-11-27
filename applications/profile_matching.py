import json
import re
from functools import partial
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from ai.configuration import get_chat_client, provider_name, required_setting
from ai.contracts import strict_json_format
from ai.responses import response_content

from .llm_operations import OPERATION_HTTP_STATUS, Status, complete_call, expire_running_calls
from .models import Application
from .profile_catalog import PROFILE_IDS
from .prompts import PromptTexts
from .review_models import ReviewCall
from .reviews import can_match_profiles


MATCH_STAGE = "profile_matcher"


def catalog_names(catalog):
    return {
        int(profile_id): name.strip()
        for profile_id, name in re.findall(r"^## (\d+) (.+)$", catalog, re.MULTILINE)
    }


def profile_match_format(catalog_ids):
    return strict_json_format("profile_match", {
        "profile_ids": {"type": "array", "items": {"type": "integer", "enum": list(catalog_ids)}},
    })


def parse_profile_ids(content, catalog_ids, *, legacy=False):
    result = json.loads(content)
    if legacy:
        ids = result
    elif isinstance(result, dict) and result.keys() == {"profile_ids"}:
        ids = result["profile_ids"]
    else:
        raise ValueError("В ответе отсутствует список направлений profile_ids.")
    if not isinstance(ids, list) or any(type(value) is not int for value in ids):
        raise ValueError("Ожидался массив номеров направлений.")
    selected = set(ids)
    if len(selected) != len(ids) or not selected.issubset(catalog_ids):
        raise ValueError("Повторяющийся или неизвестный номер направления.")
    return [profile_id for profile_id in catalog_ids if profile_id in selected]


def match_state(call):
    recommended = None
    if call.status == Status.SUCCESS:
        names = catalog_names(call.request["messages"][1]["content"])
        recommended = parse_profile_ids(
            response_content(call.response), names, legacy="response_format" not in call.request,
        )
    return {
        "id": call.pk,
        "status": call.status,
        "recommended_profile_ids": recommended,
        "error": call.error,
    }


def latest_match(application, fields):
    return application.llm_calls.filter(
        stage=MATCH_STAGE, status=Status.SUCCESS, application_fields=fields
    ).order_by("-finished_at", "-pk").first()


def match_response(call):
    return match_state(call), OPERATION_HTTP_STATUS[call.status]


def match_messages(prompts, fields):
    encoded = json.dumps({"fields": fields}, ensure_ascii=False)
    encoded = encoded.replace("<", r"\u003c").replace(">", r"\u003e")
    return [
        {"role": "system", "content": prompts.profile_matcher},
        {"role": "system", "content": prompts.profiles},
        {"role": "user", "content": f"<application_data>\n{encoded}\n</application_data>"},
    ]


def run_profile_match(session_key, fields, operation_key):
    with transaction.atomic():
        application = Application.objects.filter(
            session_key=session_key, status=Application.Status.DRAFT
        ).first()
        if application is None:
            return {"error": "Сначала проверьте заявку."}, 409

        expire_running_calls(application)
        calls = application.llm_calls.filter(stage=MATCH_STAGE)
        prior = calls.filter(operation_key=operation_key).first() if operation_key else None
        active = prior or calls.filter(status=Status.RUNNING).first()
        if active:
            if active.application_fields != fields:
                return {"error": "Запрос подбора относится к другому тексту заявки."}, 409
            return match_response(active)

        if application.llm_calls.filter(status=Status.RUNNING).exists():
            return {"error": "Дождитесь окончания проверки заявки."}, 409
        if not can_match_profiles(application, fields):
            return {"error": "Требуется проверка текущего текста заявки."}, 409

        cached = latest_match(application, fields)
        if cached:
            if application.fields != fields:
                application.update_fields(fields)
            return match_response(cached)

        try:
            client = get_chat_client()
            model = required_setting("AI_MODEL")
            provider = provider_name()
            prompts = PromptTexts.objects.get(pk=1)
            catalog_ids = tuple(catalog_names(prompts.profiles))
            if set(catalog_ids) != PROFILE_IDS:
                raise ImproperlyConfigured("Справочник подбора направлений настроен неверно.")
        except ImproperlyConfigured as error:
            return {"error": str(error)}, 503

        if application.fields != fields:
            application.update_fields(fields)
        call = ReviewCall.objects.create(
            application=application,
            stage=MATCH_STAGE,
            operation_key=operation_key or uuid4(),
            model=model,
            provider=provider,
            application_fields=fields,
            request={
                "model": model,
                "messages": match_messages(prompts, fields),
                "response_format": profile_match_format(catalog_ids),
            },
        )

    complete_call(
        call, client, partial(parse_profile_ids, catalog_ids=catalog_ids),
        "ИИ-сервис вернул некорректные номера направлений.",
    )
    return match_response(call)
