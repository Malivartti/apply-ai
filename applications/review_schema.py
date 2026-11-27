from .models import APPLICATION_FIELDS


ISSUE_SEVERITIES = ("blocking", "advice")
RELATED_FIELDS = ("", *APPLICATION_FIELDS)
FIELD_STATUSES = ("ok", "needs_work")
MAX_ISSUES_PER_FIELD = 5


def required_object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


ISSUE_SCHEMA = required_object({
    "criterion": {"type": "string"},
    "severity": {"type": "string", "enum": list(ISSUE_SEVERITIES)},
    "comment": {"type": "string"},
    "hint": {"type": "string"},
    "related_field": {
        "type": "string",
        "enum": list(RELATED_FIELDS),
        "description": "Имя связанного поля. Если связи нет, передай пустую строку.",
    },
})

FIELD_SCHEMA = required_object({
    "status": {
        "type": "string",
        "enum": list(FIELD_STATUSES),
        "description": "needs_work при наличии blocking, иначе ok.",
    },
    "issues": {"type": "array", "items": ISSUE_SCHEMA, "maxItems": MAX_ISSUES_PER_FIELD},
})

REVIEW_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "application_review",
        "strict": True,
        "schema": required_object({
            "fields": required_object({name: FIELD_SCHEMA for name in APPLICATION_FIELDS}),
        }),
    },
}
