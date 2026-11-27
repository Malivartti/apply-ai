import json
from ai.responses import response_content

from .models import APPLICATION_FIELDS
from .review_schema import ISSUE_SCHEMA, ISSUE_SEVERITIES, MAX_ISSUES_PER_FIELD, RELATED_FIELDS


def review_messages(prompt, fields, previous):
    data = {"fields": fields}
    if previous:
        data["previous_review"] = saved_review(previous)
        data["changed_fields"] = [name for name in fields if fields[name] != previous.application_fields[name]]
    encoded = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c").replace(">", r"\u003e")
    return [
        {"role": "system", "content": prompt},
        {"role": "user", "content": f"<application_data>\n{encoded}\n</application_data>"},
    ]


def validate_issue(issue):
    if not isinstance(issue, dict) or issue.keys() != ISSUE_SCHEMA["properties"].keys():
        raise ValueError("Некорректные поля замечания.")
    if any(not isinstance(value, str) for value in issue.values()):
        raise ValueError("Некорректный тип значения в замечании.")
    if any(not issue[name].strip() for name in ("criterion", "comment", "hint")):
        raise ValueError("Замечание не содержит критерия, пояснения или подсказки.")
    if issue["severity"] not in ISSUE_SEVERITIES or issue["related_field"] not in RELATED_FIELDS:
        raise ValueError("Некорректный тип замечания или связанное поле.")


def parse_review(content):
    result = json.loads(content)
    if not isinstance(result, dict) or result.keys() != {"fields"}:
        raise ValueError("В ответе редактора отсутствует объект fields.")
    fields = result["fields"]
    if not isinstance(fields, dict) or fields.keys() != set(APPLICATION_FIELDS):
        raise ValueError("Ответ редактора должен описывать шесть полей.")
    for entry in fields.values():
        if not isinstance(entry, dict) or entry.keys() != {"status", "issues"}:
            raise ValueError("Некорректное описание поля.")
        issues = entry["issues"]
        if not isinstance(issues, list) or len(issues) > MAX_ISSUES_PER_FIELD:
            raise ValueError("Некорректный список замечаний.")
        for issue in issues:
            validate_issue(issue)
        issues.sort(key=lambda issue: issue["severity"] != "blocking")
        expected_status = "needs_work" if issues and issues[0]["severity"] == "blocking" else "ok"
        if entry["status"] != expected_status:
            raise ValueError("Статус поля не соответствует замечаниям.")
    return result


def saved_review(call):
    return parse_review(response_content(call.response))
