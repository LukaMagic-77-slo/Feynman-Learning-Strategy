"""只处理监控数据，不改写模型请求、工具输入或聊天历史。"""
import json
import re
from dataclasses import fields, replace


_API_KEY = re.compile(r"(?<![a-zA-Z0-9])sk-[a-zA-Z0-9_-]{6,}", re.IGNORECASE)
_EMAIL = re.compile(
    r"(?<![a-zA-Z0-9._%+-])([a-zA-Z0-9])[\w.%+-]*@"
    r"([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.[a-zA-Z]{2,})",
    re.ASCII,
)
_ID_CARD = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])"
    r"(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
_PHONE = re.compile(r"(?<![\d.])(?:\+86[ -]?)?(1[3-9]\d)[ -]?\d{4}[ -]?(\d{4})(?!\d)")
_SECRET_KEYS = {"api_key", "apikey", "authorization", "password", "access_token", "refresh_token"}
_CONTENT_FIELDS = {"question", "answer", "instructions", "prompt", "user_answer", "tool_args"}


def redact_text(text: str) -> str:
    text = _API_KEY.sub("[API_KEY]", text)
    text = _EMAIL.sub(r"\1***@\2", text)
    text = _ID_CARD.sub("[ID_CARD]", text)
    return _PHONE.sub(r"\1****\2", text)


def redact_data(value, *, _depth=0):
    if _depth > 40:
        return "[REDACTED]"
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if str(key).lower().replace("-", "_") in _SECRET_KEYS
            else redact_data(item, _depth=_depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_data(item, _depth=_depth + 1) for item in value]
    if isinstance(value, str):
        if value.lstrip().startswith(("[", "{")):
            try:
                decoded = json.loads(value)
            except RecursionError:
                return "[REDACTED]"
            except ValueError:
                return redact_text(value)
            safe = redact_data(decoded, _depth=_depth + 1)
            return value if safe == decoded else json.dumps(safe, ensure_ascii=False)
        return redact_text(value)
    if type(value) is int and (_PHONE.fullmatch(str(value)) or _ID_CARD.fullmatch(str(value))):
        return redact_text(str(value))
    return value


def redact_record(record):
    return replace(record, **{
        field.name: redact_data(getattr(record, field.name))
        for field in fields(record) if field.name in _CONTENT_FIELDS
    })
