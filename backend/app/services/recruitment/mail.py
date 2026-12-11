"""Read recent recruitment-looking mail through the official Gmail and Microsoft Graph APIs.

Only fixed API hosts are called, with the read-only token from M11. Gmail is asked for
recruitment keywords only; Graph results are filtered the same way before anything is kept.
Bodies are converted to plain text, truncated and returned in memory: callers classify
them and drop them. Nothing here follows links found in a message.
"""

import base64
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import getaddresses, parsedate_to_datetime
from urllib.parse import urlsplit

import httpx

from app.services.discovery.sources.common import html_to_text

MAX_MESSAGES = 50
MAX_BODY_CHARS = 20_000
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
GRAPH = "https://graph.microsoft.com/v1.0/me"
# Words that recruitment mail nearly always contains. Gmail runs this as a search query,
# so non-matching mail is never downloaded.
KEYWORDS = (
    "application",
    "applying",
    "applied",
    "candidate",
    "candidacy",
    "interview",
    "assessment",
    "recruiter",
    "recruiting",
    "position",
    "offer",
    "hiring",
    "role",
)
GMAIL_QUERY = "(" + " OR ".join(KEYWORDS) + ") -category:promotions -category:social"
_GMAIL_ID = re.compile(r"^[0-9a-zA-Z]{1,64}$")
OUTLOOK_HOSTS = {"outlook.office365.com", "outlook.office.com", "outlook.live.com"}


class MailFetchError(Exception):
    """Safe to show: never includes the provider's response body."""


@dataclass
class MailMessage:
    provider_message_id: str
    sender_name: str
    sender: str
    subject: str
    received_at: datetime
    body: str = field(repr=False)
    web_link: str | None


def _get(
    client: httpx.Client, url: str, token: str, *, params: dict, headers: dict | None = None
) -> dict:
    try:
        response = client.get(
            url, params=params, headers={"Authorization": f"Bearer {token}", **(headers or {})}
        )
    except httpx.HTTPError as exc:
        raise MailFetchError("Could not reach the mailbox provider.") from exc
    if response.status_code == 401:
        raise MailFetchError("The mailbox rejected the connection. Reconnect it.")
    if response.status_code == 429:
        raise MailFetchError("The mailbox provider asked us to slow down. Try again later.")
    if not response.is_success:
        raise MailFetchError(f"The mailbox provider returned an error ({response.status_code}).")
    try:
        data = response.json()
    except ValueError as exc:
        raise MailFetchError("The mailbox provider sent an unreadable response.") from exc
    if not isinstance(data, dict):
        raise MailFetchError("The mailbox provider sent an unexpected response.")
    return data


def _address(value: str) -> tuple[str, str]:
    pairs = getaddresses([value or ""])
    name, addr = pairs[0] if pairs else ("", "")
    return name.strip()[:200], addr.strip().lower()[:320]


def looks_like_recruitment(*texts: str) -> bool:
    blob = " ".join(texts).casefold()
    return any(re.search(rf"\b{k}", blob) for k in KEYWORDS)


# --- Gmail ---------------------------------------------------------------------------


def _b64(data: str) -> str:
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
    except (ValueError, TypeError):
        return ""


def _gmail_body(payload: dict) -> str:
    """Prefer text/plain; fall back to text/html converted to text. Attachments ignored."""
    plain: list[str] = []
    html: list[str] = []
    stack = [payload]
    while stack and len(stack) < 200:
        part = stack.pop()
        if not isinstance(part, dict):
            continue
        stack.extend(part.get("parts") or [])
        if part.get("filename"):
            continue
        data = (part.get("body") or {}).get("data")
        if not data:
            continue
        if part.get("mimeType") == "text/plain":
            plain.append(_b64(data))
        elif part.get("mimeType") == "text/html":
            html.append(html_to_text(_b64(data)))
    return ("\n".join(plain) or "\n".join(html))[:MAX_BODY_CHARS]


def fetch_gmail(client: httpx.Client, token: str, after: datetime) -> list[MailMessage]:
    listing = _get(
        client,
        f"{GMAIL}/messages",
        token,
        params={"q": f"after:{int(after.timestamp())} {GMAIL_QUERY}", "maxResults": MAX_MESSAGES},
    )
    messages = []
    for ref in (listing.get("messages") or [])[:MAX_MESSAGES]:
        mid = str(ref.get("id", ""))
        if not _GMAIL_ID.match(mid):
            continue
        data = _get(client, f"{GMAIL}/messages/{mid}", token, params={"format": "full"})
        payload = data.get("payload") or {}
        headers = {
            str(h.get("name", "")).casefold(): str(h.get("value", ""))
            for h in payload.get("headers") or []
        }
        name, sender = _address(headers.get("from", ""))
        try:
            received = datetime.fromtimestamp(int(data.get("internalDate")) / 1000, UTC)
        except (TypeError, ValueError):
            try:
                received = parsedate_to_datetime(headers.get("date", "")).astimezone(UTC)
            except (TypeError, ValueError):
                received = datetime.now(UTC)
        messages.append(
            MailMessage(
                provider_message_id=mid,
                sender_name=name,
                sender=sender,
                subject=headers.get("subject", "")[:500],
                received_at=received,
                body=_gmail_body(payload),
                web_link=f"https://mail.google.com/mail/u/0/#all/{mid}",
            )
        )
    return messages


# --- Microsoft Graph -----------------------------------------------------------------


def _outlook_link(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 1000:
        return None
    parts = urlsplit(value)
    if parts.scheme == "https" and parts.hostname in OUTLOOK_HOSTS and not parts.username:
        return value
    return None


def fetch_outlook(client: httpx.Client, token: str, after: datetime) -> list[MailMessage]:
    since = after.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = _get(
        client,
        f"{GRAPH}/messages",
        token,
        params={
            "$filter": f"receivedDateTime ge {since}",
            "$orderby": "receivedDateTime desc",
            "$top": str(MAX_MESSAGES),
            "$select": "id,subject,from,receivedDateTime,body,webLink",
        },
        # Graph converts HTML bodies to text on its side.
        headers={"Prefer": 'outlook.body-content-type="text"'},
    )
    messages = []
    for item in (data.get("value") or [])[:MAX_MESSAGES]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        sender = (item.get("from") or {}).get("emailAddress") or {}
        body = item.get("body") or {}
        text = str(body.get("content") or "")
        if body.get("contentType") == "html":
            text = html_to_text(text)
        subject = str(item.get("subject") or "")[:500]
        if not looks_like_recruitment(subject, text[:3000]):
            continue  # never kept: not recruitment mail
        try:
            received = datetime.fromisoformat(
                str(item.get("receivedDateTime")).replace("Z", "+00:00")
            )
        except ValueError:
            received = datetime.now(UTC)
        messages.append(
            MailMessage(
                provider_message_id=item["id"][:200],
                sender_name=str(sender.get("name") or "")[:200],
                sender=str(sender.get("address") or "").lower()[:320],
                subject=subject,
                received_at=received,
                body=text[:MAX_BODY_CHARS],
                web_link=_outlook_link(item.get("webLink")),
            )
        )
    return messages


def fetch(client: httpx.Client, provider: str, token: str, after: datetime) -> list[MailMessage]:
    if provider == "gmail":
        return fetch_gmail(client, token, after)
    if provider == "outlook":
        return fetch_outlook(client, token, after)
    raise MailFetchError("Unsupported mailbox provider.")
