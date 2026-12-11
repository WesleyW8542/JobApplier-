import logging

import pytest

from app.core.logging import REDACTED, RedactionFilter, redact

# Synthetic values only.
CASES = [
    ('{"password": "hunter2-synthetic"}', "hunter2-synthetic"),
    ("password=hunter2-synthetic&user=a", "hunter2-synthetic"),
    ("api_key: abcDEF123synthetic", "abcDEF123synthetic"),
    ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.synthetic", "eyJhbGciOiJIUzI1NiJ9.synthetic"),
    ("key sk-ant-api03-SYNTHETICSYNTHETIC0000 used", "sk-ant-api03-SYNTHETICSYNTHETIC0000"),
    ("key sk-proj-SYNTHETICSYNTHETIC0000 used", "sk-proj-SYNTHETICSYNTHETIC0000"),
    ("verification_code=482913", "482913"),
    ("refresh_token='1//synthetic-refresh'", "1//synthetic-refresh"),
]


@pytest.mark.parametrize(("text", "secret"), CASES)
def test_redact_removes_secret(text, secret):
    out = redact(text)
    assert secret not in out
    assert REDACTED in out


def test_redact_leaves_ordinary_text_alone():
    text = "Applied to Software Engineer Intern at Example Corp"
    assert redact(text) == text


def test_filter_redacts_formatted_args():
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1, "login with password=%s", ("synthetic-pw",), None
    )
    RedactionFilter().filter(record)
    assert "synthetic-pw" not in record.getMessage()
