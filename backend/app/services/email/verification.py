"""Select a single registration message without storing its contents."""

import re
from datetime import datetime

from app.models.base import utcnow
from app.services.email.base import EmailProvider, EmailSearch

_CODE = re.compile(r"Practice verification code: ([0-9]{6})")
_SUBJECT = "Verify your practice email"


async def registration_code(
    mailbox: EmailProvider,
    *,
    recipient: str,
    sender: str,
    started_at: datetime,
    expires_at: datetime,
) -> str | None:
    if utcnow() >= expires_at:
        return None
    domain = sender.rsplit("@", 1)[-1].casefold()
    messages = await mailbox.search(
        EmailSearch(
            sender_domains=[domain],
            received_after=started_at,
            subject_contains=_SUBJECT,
            max_results=10,
        )
    )
    matches = {
        message.provider_message_id
        for message in messages
        if message.sender_domain.casefold() == domain
        and message.sender.casefold() == sender.casefold()
        and message.recipient.casefold() == recipient.casefold()
        and message.subject == _SUBJECT
        and started_at <= message.received_at <= min(expires_at, utcnow())
    }
    if len(matches) != 1:
        return None
    body = await mailbox.get_body_text(matches.pop())
    match = _CODE.fullmatch(body.strip())
    return match[1] if match and utcnow() < expires_at else None
