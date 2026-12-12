"""Fetch a posting's full text from the employer's job system, for screening.

GitHub job lists give only a title and a link, so mandatory requirements (degree level,
graduation window, experience) can't be read from them. Most application systems publish
each posting as public JSON, which is cheaper and more stable than rendering the page:

- Greenhouse   boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}
- Lever        api.lever.co/v0/postings/{company}/{id}
- Ashby        api.ashbyhq.com/posting-api/job-board/{board} (one request per board)
- SmartRecruiters  api.smartrecruiters.com/v1/companies/{company}/postings/{id}
- Workday      {tenant}.wdN.myworkdayjobs.com/wday/cxs/{tenant}/{site}/job/{path}
- Oracle Recruiting  {host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails
- Other employer sites: the schema.org JobPosting most career pages embed for search
  engines. Only public https hosts (``targets.detect_site``), at most 3 redirects, each
  checked again.

Everything fetched is untrusted text: it's stored as plain text and pattern-matched or
fenced as data for an AI, never followed. Requests are few (a bounded batch per check),
small and identify the software, not the user.
"""

import asyncio
import json
import re
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit

import httpx

from app.services.applications.ats.targets import detect_site
from app.services.discovery.sources.common import (
    MAX_DESCRIPTION_CHARS,
    USER_AGENT,
    html_to_text,
)

MAX_BYTES = 3 * 1024 * 1024
TIMEOUT = 15.0
CONCURRENCY = 4


@dataclass(frozen=True)
class Posting:
    status: str  # fetched | closed | unavailable | retry (rate limited or down: try later)
    text: str = ""
    accepting: bool | None = None  # what the system says, when it says it


UNAVAILABLE = Posting("unavailable")
RETRY = Posting("retry")
CLOSED = Posting("closed", accepting=False)

_GREENHOUSE = re.compile(
    r"^https://(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/([\w-]+)/jobs/(\d{1,20})"
)
_LEVER = re.compile(r"^https://jobs\.(?:eu\.)?lever\.co/([\w.-]+)/([0-9a-f-]{36})")
_ASHBY = re.compile(r"^https://jobs\.ashbyhq\.com/([\w.%-]+)/([0-9a-f-]{36})")
_SMART = re.compile(r"^https://(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)/(\d{6,20})")
_WORKDAY = re.compile(
    r"^https://(([\w-]+)\.wd\d{1,3}\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)/job/"
    r"([^?#]+)"
)
_ORACLE = re.compile(
    r"^https://([\w.-]+\.oraclecloud\.com)/hcmUI/CandidateExperience/[\w-]+/sites/([\w-]+)/"
    r"(?:job|requisitions/preview)/(\d{1,20})"
)


class _Gone(Exception):
    pass


class _Busy(Exception):
    """429 or 5xx: the site asked us to slow down. Never retried within the batch."""


async def _get(client: httpx.AsyncClient, url: str) -> bytes:
    async with client.stream("GET", url) as res:
        if res.status_code in (404, 410):
            raise _Gone
        if res.status_code == 429 or res.status_code >= 500:
            raise _Busy
        if res.status_code != 200:
            raise httpx.HTTPStatusError("status", request=res.request, response=res)
        body = bytearray()
        async for chunk in res.aiter_bytes():
            body.extend(chunk)
            if len(body) > MAX_BYTES:
                raise httpx.HTTPError("too large")
    return bytes(body)


async def _json(client: httpx.AsyncClient, url: str) -> object:
    try:
        return json.loads(await _get(client, url))
    except ValueError as exc:
        raise httpx.HTTPError("not json") from exc


def _text(*parts: object) -> str:
    chunks = [html_to_text(p) if isinstance(p, str) and "<" in p else str(p or "") for p in parts]
    return "\n\n".join(c.strip() for c in chunks if c and c.strip())[:MAX_DESCRIPTION_CHARS]


class Fetcher:
    """One batch of fetches: shares a client and the per-board Ashby lists."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.transport = transport
        self._ashby: dict[str, dict[str, dict]] = {}
        self._lock = asyncio.Lock()
        self._busy: set[str] = set()  # hosts that rate limited us: left alone this batch

    async def __aenter__(self) -> "Fetcher":
        self.client = httpx.AsyncClient(
            transport=self.transport,
            timeout=TIMEOUT,
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html"},
        )
        return self

    async def __aexit__(self, *exc) -> None:
        await self.client.aclose()

    async def many(self, urls: list[str]) -> list[Posting]:
        gate = asyncio.Semaphore(CONCURRENCY)

        async def one(url: str) -> Posting:
            async with gate:
                return await self.fetch(url)

        return list(await asyncio.gather(*(one(u) for u in urls)))

    async def fetch(self, url: str) -> Posting:
        host = urlsplit(url.strip()).hostname or ""
        if host in self._busy:
            return RETRY
        try:
            return await self._fetch(url.strip())
        except _Gone:
            return CLOSED
        except (_Busy, httpx.TimeoutException):
            self._busy.add(host)
            return RETRY
        except (httpx.HTTPError, KeyError, TypeError, IndexError, AttributeError, ValueError):
            return UNAVAILABLE

    async def _fetch(self, url: str) -> Posting:
        c = self.client
        if m := _GREENHOUSE.match(url):
            data = await _json(c, f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}")
            return Posting("fetched", _text(html_to_text(data["content"], escaped=True)), True)
        if m := _LEVER.match(url):
            data = await _json(c, f"https://api.lever.co/v0/postings/{m[1]}/{m[2]}")
            lists = [
                f"{x.get('text', '')}\n{html_to_text(x.get('content'))}"
                for x in data.get("lists", [])
            ]
            body = _text(data.get("descriptionPlain"), *lists, data.get("additionalPlain"))
            return Posting("fetched", body, True)
        if m := _ASHBY.match(url):
            jobs = await self._ashby_board(m[1])
            job = jobs.get(m[2])
            if job is None:
                return CLOSED
            return Posting(
                "fetched", _text(job.get("descriptionPlain") or job.get("descriptionHtml")), True
            )
        if m := _SMART.match(url):
            data = await _json(
                c, f"https://api.smartrecruiters.com/v1/companies/{m[1]}/postings/{m[2]}"
            )
            sections = (data.get("jobAd") or {}).get("sections") or {}
            body = _text(*(
                f"{s.get('title', '')}\n{html_to_text(s.get('text'))}"
                for s in sections.values() if isinstance(s, dict)
            ))  # fmt: skip
            return Posting("fetched", body, data.get("active", True) is not False)
        if m := _WORKDAY.match(url):
            path = "/".join(quote(p, safe="-_.~%") for p in m[4].split("/") if p)
            data = await _json(c, f"https://{m[1]}/wday/cxs/{m[2]}/{m[3]}/job/{path}")
            info = data["jobPostingInfo"]
            if info.get("canApply") is False:
                return CLOSED
            return Posting("fetched", _text(info.get("jobDescription")), True)
        if m := _ORACLE.match(url):
            finder = quote(f'ById;siteNumber={m[2]},Id="{m[3]}"', safe=";=,")
            data = await _json(
                c,
                f"https://{m[1]}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
                f"?expand=all&onlyData=true&finder={finder}",
            )
            items = data.get("items") or []
            if not items:
                return CLOSED
            it = items[0]
            body = _text(
                it.get("ExternalDescriptionStr"),
                it.get("ExternalResponsibilitiesStr"),
                it.get("ExternalQualificationsStr"),
            )
            return Posting("fetched", body, True)
        return await self._schema_org(url)

    def _known(self, url: str) -> bool:
        return any(rx.match(url) for rx in (_GREENHOUSE, _LEVER, _ASHBY, _SMART, _WORKDAY, _ORACLE))

    async def _ashby_board(self, board: str) -> dict[str, dict]:
        async with self._lock:
            if board not in self._ashby:
                data = await _json(
                    self.client, f"https://api.ashbyhq.com/posting-api/job-board/{board}"
                )
                self._ashby[board] = {
                    str(j.get("id")): j for j in data.get("jobs", []) if isinstance(j, dict)
                }
            return self._ashby[board]

    async def _schema_org(self, url: str) -> Posting:
        """A career page's embedded schema.org JobPosting. Public https hosts only."""
        for hop in range(4):
            if hop and self._known(url):
                return await self._fetch(url)  # a careers page that hands off to an ATS
            target = detect_site(url)
            if target is None:
                return UNAVAILABLE
            async with self.client.stream("GET", target.apply_url) as res:
                if res.status_code in (301, 302, 303, 307, 308):
                    url = urljoin(target.apply_url, res.headers.get("location", ""))
                    continue
                if res.status_code in (404, 410):
                    raise _Gone
                if res.status_code == 429 or res.status_code >= 500:
                    raise _Busy
                if res.status_code != 200 or "html" not in res.headers.get("content-type", ""):
                    return UNAVAILABLE
                body = bytearray()
                async for chunk in res.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        return UNAVAILABLE
            return _job_posting(body.decode("utf-8", "replace"))
        return UNAVAILABLE


_LD = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I
)


def _job_posting(html: str) -> Posting:
    for block in _LD.findall(html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for item in items:
            if isinstance(item, dict) and item.get("@type") in ("JobPosting", ["JobPosting"]):
                parts = [item.get("description")]
                for key in ("qualifications", "responsibilities", "educationRequirements",
                            "experienceRequirements"):  # fmt: skip
                    value = item.get(key)
                    parts.append(value if isinstance(value, str) else None)
                text = _text(*parts)
                if text:
                    return Posting("fetched", text, None)
    return UNAVAILABLE
