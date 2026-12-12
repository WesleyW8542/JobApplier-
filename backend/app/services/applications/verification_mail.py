"""Find an employer site's account-verification email in the user's connected Gmail.

Deterministic and narrow: one search for verification words after the account was created,
then only messages sent from the employer's own domain (or a hiring system that sends mail
for employers) count. A link is returned only when it points back to the same employer
domain the browser is on; otherwise a numeric code near the word "code". Codes and links
are never logged, stored or sent to an AI model.
"""

import html
import re
import uuid
from datetime import datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.email import EmailConnection
from app.services.applications.ats.engine import Verification
from app.services.applications.ats.targets import site_of
from app.services.credentials.vault import CredentialVault, VaultUnavailable
from app.services.email import connections, oauth
from app.services.recruitment.mail import GMAIL, MailFetchError, _address, _b64, _get

# Hiring systems that send verification mail on an employer's behalf.
SENDER_SITES = frozenset(
    {
        "myworkday.com", "workday.com", "myworkdayjobs.com", "icims.com", "taleo.net",
        "oracle.com", "oraclecloud.com", "successfactors.com", "successfactors.eu", "sapsf.com",
        "smartrecruiters.com", "avature.net", "jobvite.com", "eightfold.ai", "phenompeople.com",
        "ultipro.com", "ukg.com", "paylocity.com", "dayforcehcm.com", "brassring.com",
        "kenexa.com", "workable.com", "recruitee.com", "bamboohr.com", "teamtailor.com",
        "rippling.com", "greenhouse-mail.io", "hire.lever.co", "ashbyhq.com",
    }
)
QUERY = (
    '(verify OR verification OR confirm OR activate OR activation OR code OR passcode '
    'OR "one-time")'
)
_URL = re.compile(r"https://[^\s\"'<>()]+")
_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_CODE = re.compile(r"(?:code|passcode|pin|otp)\b\D{0,40}?\b([0-9]{4,8})\b", re.IGNORECASE)
_VERIFY_PATH = re.compile(r"verif|confirm|activat|validat|token|register", re.IGNORECASE)


def _texts(payload: dict) -> tuple[str, list[str]]:
    """Plain text and every https link in a Gmail message payload. Attachments ignored."""
    text: list[str] = []
    links: list[str] = []
    stack = [payload]
    while stack and len(stack) < 200:
        part = stack.pop()
        if not isinstance(part, dict):
            continue
        stack.extend(part.get("parts") or [])
        data = (part.get("body") or {}).get("data")
        if part.get("filename") or not data:
            continue
        body = _b64(data)[:100_000]
        if part.get("mimeType") == "text/html":
            links.extend(html.unescape(href) for href in _HREF.findall(body))
            body = re.sub(r"<[^>]+>", " ", body)
        text.append(html.unescape(body))
        links.extend(_URL.findall(body))
    return " ".join(" ".join(text).split()), links


def _from_message(data: dict, sites: frozenset[str], since: datetime) -> Verification | None:
    payload = data.get("payload") or {}
    headers = {
        str(h.get("name", "")).casefold(): str(h.get("value", ""))
        for h in payload.get("headers") or []
    }
    _, sender = _address(headers.get("from", ""))
    sender_site = site_of(sender.rsplit("@", 1)[-1]) if "@" in sender else ""
    if sender_site not in sites and sender_site not in SENDER_SITES:
        return None
    try:
        received = int(data.get("internalDate")) / 1000
    except (TypeError, ValueError):
        return None
    if received < since.timestamp() - 60:
        return None
    text, links = _texts(payload)
    for link in links:
        host = re.match(r"https://([^/:?#]+)", link)
        if host and site_of(host[1]) in sites and _VERIFY_PATH.search(link) and len(link) < 2000:
            return Verification(link=link)
    code = _CODE.search(text)
    return Verification(code=code[1]) if code else None


def find(
    db: Session, vault: CredentialVault, user_id: uuid.UUID, sites: frozenset[str], since: datetime
) -> Verification | None:
    """The newest matching verification from ``sites`` sent after ``since``, or None."""
    rows = db.scalars(
        select(EmailConnection).where(
            EmailConnection.user_id == user_id,
            EmailConnection.provider == "gmail",
            EmailConnection.status == "connected",
        )
    ).all()
    after = int((since - timedelta(minutes=1)).timestamp())
    with httpx.Client(timeout=15, follow_redirects=False) as client:
        for row in rows:
            try:
                token = connections.access_token(db, vault, client, row)
                listing = _get(
                    client,
                    f"{GMAIL}/messages",
                    token,
                    params={"q": f"after:{after} {QUERY}", "maxResults": 10},
                )
                for ref in (listing.get("messages") or [])[:10]:
                    mid = str(ref.get("id", ""))
                    if not re.fullmatch(r"[0-9a-zA-Z]{1,64}", mid):
                        continue
                    data = _get(client, f"{GMAIL}/messages/{mid}", token, params={"format": "full"})
                    found = _from_message(data, sites, since)
                    if found is not None:
                        return found
            except (MailFetchError, oauth.OAuthError, VaultUnavailable):
                continue
    return None
