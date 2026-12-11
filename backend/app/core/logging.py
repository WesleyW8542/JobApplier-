"""Structured logging with secret redaction.

Every log record passes through ``RedactionFilter`` before it is emitted, so a
mistaken ``logger.info(f"... {token}")`` does not leak credentials. Redaction is a
safety net, not a licence to log secrets: code must still avoid logging them.
"""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

REDACTED = "[REDACTED]"

# Keys whose values are always secret, in key=value, "key": "value" or key: value form.
_SENSITIVE_KEYS = (
    r"password|passwd|secret|token|api[_-]?key|authorization|cookie|session|"
    r"verification[_-]?code|otp|client[_-]?secret|refresh[_-]?token|access[_-]?token"
)
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Authorization headers: redact the whole value (scheme + credential), first.
    (re.compile(r"(authorization\s*[:=]\s*)[^\r\n\"',]+", re.I), rf"\1{REDACTED}"),
    # "password": "abc"  /  'token': 'abc'
    (
        re.compile(rf"""(["']?(?:{_SENSITIVE_KEYS})["']?\s*[:=]\s*)(["'])(.*?)\2""", re.I),
        rf"\1\2{REDACTED}\2",
    ),
    # password=abc  /  token: abc  (unquoted, until whitespace, comma or ampersand)
    (re.compile(rf"""((?:{_SENSITIVE_KEYS})\s*[:=]\s*)([^\s"',&]+)""", re.I), rf"\1{REDACTED}"),
    # Authorization: Bearer xyz
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.I), rf"\1{REDACTED}"),
    # Well-known provider key shapes
    (re.compile(r"sk-(?:ant-)?[A-Za-z0-9_-]{16,}"), REDACTED),
    (re.compile(r"AIza[0-9A-Za-z_-]{30,}"), REDACTED),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"), REDACTED),
]


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if request_id := request_id_var.get():
            payload["request_id"] = request_id
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO", json_output: bool = True) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RedactionFilter())
    handler.setFormatter(
        JsonFormatter() if json_output else logging.Formatter("%(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())

    # Uvicorn's access log duplicates our request log and includes query strings,
    # which can carry OAuth codes or tokens. Our middleware logs the path only.
    logging.getLogger("uvicorn.access").disabled = True
