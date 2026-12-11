"""Optional outgoing mail through SMTP, configured only by environment variables.

Uses the standard library, so there is no paid dependency. Messages are plain text and go
only to the account's own email address. The SMTP password comes from ``SMTP_PASSWORD`` and is
never logged or shown; errors name the exception type, not the server's reply.
"""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.config import Settings

TIMEOUT_SECONDS = 20
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class MailError(Exception):
    """A delivery failure with a message that is safe to store and show."""


def configured(settings: Settings) -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def _check_transport(settings: Settings) -> None:
    encrypted = settings.smtp_ssl or settings.smtp_starttls
    if not encrypted and settings.smtp_host not in LOCAL_HOSTS:
        raise MailError("Refusing to send mail without TLS to a remote server.")


def send(settings: Settings, to: str, subject: str, body: str) -> None:
    if not configured(settings):
        raise MailError("Email delivery is not configured.")
    _check_transport(settings)
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = " ".join(subject.split())  # no header injection through newlines
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain="jobapplier.local")
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(body)

    context = ssl.create_default_context()
    try:
        if settings.smtp_ssl:
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context
            )
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS)
        with server:
            if settings.smtp_starttls and not settings.smtp_ssl:
                server.starttls(context=context)
            if settings.smtp_username:
                password = (
                    settings.smtp_password.get_secret_value() if settings.smtp_password else ""
                )
                server.login(settings.smtp_username, password)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(
            f"The mail server didn't accept the report ({type(exc).__name__})."
        ) from exc
