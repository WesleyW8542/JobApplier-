"""Shared helpers for source adapters: bounded HTTP fetches, HTML to text, dates."""

import json
import re
from datetime import UTC, datetime
from html import unescape
from html.parser import HTMLParser

import httpx

from app import __version__
from app.services.discovery.base import EmploymentType

# Generic and honest: identifies the software, never the person running it.
USER_AGENT = f"JobApplier/{__version__} (self-hosted job search assistant)"
DEFAULT_MAX_BYTES = 15 * 1024 * 1024
MAX_DESCRIPTION_CHARS = 50_000


class SourceError(Exception):
    """Message is safe to show to the user."""


async def _fetch(
    url: str,
    accept: str,
    transport: httpx.AsyncBaseTransport | None,
    max_bytes: int,
    timeout: float,
) -> bytes:
    """GET from a fixed public endpoint. No redirects, bounded size."""
    try:
        async with httpx.AsyncClient(
            transport=transport,
            timeout=timeout,
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT, "Accept": accept},
        ) as client:
            async with client.stream("GET", url) as res:
                if res.status_code == 404:
                    raise SourceError("Board not found. Check the name.")
                if res.status_code == 429:
                    raise SourceError("The job board is rate limiting requests. Try again later.")
                if res.status_code != 200:
                    raise SourceError(f"The job board answered with an error ({res.status_code}).")
                body = bytearray()
                async for chunk in res.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise SourceError("The job board's response was unexpectedly large.")
    except httpx.TimeoutException as exc:
        raise SourceError("The job board took too long to respond.") from exc
    except httpx.HTTPError as exc:
        raise SourceError("Couldn't reach the job board.") from exc
    return bytes(body)


async def fetch_json(
    url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    timeout: float = 30.0,
) -> object:
    """GET a JSON document from a fixed public endpoint."""
    body = await _fetch(url, "application/json", transport, max_bytes, timeout)
    try:
        return json.loads(body)
    except ValueError as exc:
        raise SourceError("The job board returned data we couldn't read.") from exc


async def fetch_text(
    url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    timeout: float = 30.0,
) -> str:
    """GET a UTF-8 text document (e.g. a README) from a fixed public endpoint."""
    body = await _fetch(url, "text/plain", transport, max_bytes, timeout)
    return body.decode("utf-8", errors="replace")


class _TextExtractor(HTMLParser):
    _BLOCK = {
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "section",
        "article",
        "blockquote",
    }
    _SKIP = {"script", "style", "noscript", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skipping += 1
        elif tag in self._BLOCK:
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skipping:
            self._skipping -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skipping:
            self.parts.append(data)


def html_to_text(html: str | None, *, escaped: bool = False) -> str:
    """Plain text from posting HTML. We store and show text only, so no markup survives."""
    if not html:
        return ""
    source = unescape(html) if escaped else html
    parser = _TextExtractor()
    parser.feed(source)
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_DESCRIPTION_CHARS]


def clean(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    value = " ".join(str(text).split())
    return value[:limit] or None


def parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def from_epoch(value: object, *, millis: bool = False) -> datetime | None:
    if not isinstance(value, int | float) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value / 1000 if millis else value, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


_INTERN = re.compile(r"\b(intern|internship|co-?op|apprentice)\b", re.IGNORECASE)


def guess_employment_type(raw: str | None, title: str) -> EmploymentType | None:
    """Map a source's employment label (or the title) to our small vocabulary."""
    text = (raw or "").lower().replace("-", "").replace(" ", "")
    if _INTERN.search(title) or "intern" in text:
        return EmploymentType.INTERNSHIP
    if "parttime" in text:
        return EmploymentType.PART_TIME
    if "contract" in text:
        return EmploymentType.CONTRACT
    if "temporary" in text or text == "temp":
        return EmploymentType.TEMPORARY
    if "fulltime" in text or "regular" in text or "permanent" in text:
        return EmploymentType.FULL_TIME
    return None


def looks_remote(*texts: str | None) -> bool | None:
    joined = " ".join(t for t in texts if t).lower()
    if not joined:
        return None
    return True if "remote" in joined else None
