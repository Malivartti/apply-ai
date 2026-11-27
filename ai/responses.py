import json
from decimal import Decimal, InvalidOperation

from .contracts import ChatError


def response_content(raw: str) -> str:
    try:
        content = json.loads(raw)["choices"][0]["message"]["content"]
    except (ValueError, LookupError, TypeError, RecursionError) as error:
        raise ChatError("Некорректный формат ответа ИИ-сервиса.", raw) from error
    if not isinstance(content, str):
        raise ChatError("В ответе ИИ-сервиса отсутствует текст.", raw)
    return content


def usage_fields(raw):
    try:
        usage = json.loads(raw)["usage"]
    except (TypeError, ValueError, KeyError, RecursionError):
        return {}
    if not isinstance(usage, dict):
        return {}
    values = {}
    for source, name in (("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens")):
        count = usage.get(source)
        if type(count) is int and 0 <= count < 2**63:
            values[name] = count
    try:
        cost = Decimal(str(usage.get("cost")))
        if cost.is_finite() and 0 <= cost < 10**12:
            values["cost_usd"] = cost
    except InvalidOperation:
        pass
    return values
