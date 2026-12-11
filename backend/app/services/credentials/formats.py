"""Read password-manager exports and write CSV for them. Pure functions, no database.

Supported input: JobApplier encrypted backups, Bitwarden CSV and unencrypted JSON, 1Password
1PUX and CSV, and generic browser-style CSV (name/url/username/password). Only login items
with a website, username and password become candidates; everything else is reported with a
reason so nothing disappears silently. File contents are untrusted: sizes are capped, zip
members are read by exact name with a size limit, and nothing is executed or followed.
"""

import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass
from urllib.parse import urlsplit

from pydantic import ValidationError

from app.services.credentials import backup
from app.services.credentials.schemas import AccountIn

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED_BYTES = 20 * 1024 * 1024
MAX_ITEMS = 2000

BITWARDEN_HEADER = [
    "folder",
    "favorite",
    "type",
    "name",
    "notes",
    "fields",
    "reprompt",
    "login_uri",
    "login_username",
    "login_password",
    "login_totp",
]
GENERIC_HEADER = ["name", "url", "username", "password", "note"]

# Header names for flexible CSVs (1Password CSV headers aren't documented literally).
_ALIASES = {
    "title": {"name", "title"},
    "url": {"url", "website", "login_uri", "login url", "uri", "urls"},
    "username": {"username", "login_username", "login username", "user", "email"},
    "password": {"password", "login_password", "login password"},
}
# Bitwarden "EncString" shape: "<type>.<base64>|..." e.g. "2.dZw...|...". Plain values that
# happen to look like this are rare; an export full of them is an encrypted export.
_ENC_STRING = re.compile(r"^\d\.[A-Za-z0-9+/=]{8,}\|")


class FormatError(Exception):
    """Message is safe to show to the user."""


@dataclass
class Candidate:
    index: int
    company: str
    domain: str
    username: str
    password: str


@dataclass
class Rejected:
    index: int
    title: str
    reason: str


@dataclass
class Parsed:
    format: str
    candidates: list[Candidate]
    rejected: list[Rejected]


def _hostname(url: str) -> str | None:
    value = url.strip()
    if not value:
        return None
    if "://" not in value:
        # "javascript:..." or "mailto:..." are schemes, not hostnames; "host:8443" is a port.
        head = value.split("/", 1)[0]
        if ":" in head and not head.rsplit(":", 1)[1].isdigit():
            return None
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme.lower() not in {"http", "https"}:
        return None
    return parts.hostname


def _candidate(
    index: int, title: str, urls: list[str], username: str, password: str, out: Parsed
) -> None:
    title = " ".join((title or "").split())[:200]
    if not password:
        out.rejected.append(Rejected(index, title or "(untitled)", "No password."))
        return
    if not username:
        out.rejected.append(Rejected(index, title or "(untitled)", "No username."))
        return
    host = next((h for h in (_hostname(u) for u in urls if u) if h), None)
    if host is None:
        out.rejected.append(Rejected(index, title or "(untitled)", "No website address."))
        return
    try:
        account = AccountIn(
            domain=host, company=title or host, username=username, password=password
        )
    except ValidationError:
        out.rejected.append(Rejected(index, title or host, "Website or username isn't valid."))
        return
    out.candidates.append(
        Candidate(index, account.company, account.domain, account.username, password)
    )


def _too_many(count: int) -> None:
    if count > MAX_ITEMS:
        raise FormatError(f"This file has more than {MAX_ITEMS} items.")


def _parse_bitwarden_json(doc: dict) -> Parsed:
    if doc.get("encrypted") is True or "passwordProtected" in doc:
        raise FormatError(
            "This Bitwarden export is encrypted. Export it as .json (not "
            "encrypted) or .csv, import it, then delete the file."
        )
    items = doc.get("items")
    if not isinstance(items, list):
        raise FormatError("This doesn't look like a Bitwarden export.")
    _too_many(len(items))
    out = Parsed("bitwarden_json", [], [])
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        title = str(item.get("name") or "")
        if item.get("type") != 1:
            out.rejected.append(Rejected(i, title or "(untitled)", "Not a login item."))
            continue
        login = item.get("login") if isinstance(item.get("login"), dict) else {}
        username, password = str(login.get("username") or ""), str(login.get("password") or "")
        if _ENC_STRING.match(username) or _ENC_STRING.match(password):
            raise FormatError(
                "This Bitwarden export is encrypted. Export it as .json (not "
                "encrypted) or .csv, import it, then delete the file."
            )
        uris = [str(u.get("uri") or "") for u in login.get("uris") or [] if isinstance(u, dict)]
        _candidate(i, title, uris, username, password, out)
    return out


def _parse_1pux(data: bytes) -> Parsed:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        info = archive.getinfo("export.data")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise FormatError("This doesn't look like a 1Password .1pux export.") from exc
    if info.file_size > MAX_UNZIPPED_BYTES:
        raise FormatError("This 1Password export is too large.")
    with archive.open(info) as handle:
        raw = handle.read(MAX_UNZIPPED_BYTES + 1)
    if len(raw) > MAX_UNZIPPED_BYTES:
        raise FormatError("This 1Password export is too large.")
    try:
        doc = json.loads(raw)
    except ValueError as exc:
        raise FormatError("This 1Password export is damaged.") from exc
    items = [
        item
        for account in doc.get("accounts") or []
        if isinstance(account, dict)
        for vault in account.get("vaults") or []
        if isinstance(vault, dict)
        for item in vault.get("items") or []
        if isinstance(item, dict)
    ]
    _too_many(len(items))
    out = Parsed("1password_1pux", [], [])
    for i, item in enumerate(items):
        overview = item.get("overview") if isinstance(item.get("overview"), dict) else {}
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        title = str(overview.get("title") or "")
        if item.get("state") == "archived":
            out.rejected.append(Rejected(i, title or "(untitled)", "Archived in 1Password."))
            continue
        fields = [f for f in details.get("loginFields") or [] if isinstance(f, dict)]
        by_role = {str(f.get("designation")): str(f.get("value") or "") for f in fields}
        if item.get("categoryUuid") != "001" and "password" not in by_role:
            out.rejected.append(Rejected(i, title or "(untitled)", "Not a login item."))
            continue
        urls = [str(overview.get("url") or "")] + [
            str(u.get("url") or "") for u in overview.get("urls") or [] if isinstance(u, dict)
        ]
        _candidate(i, title, urls, by_role.get("username", ""), by_role.get("password", ""), out)
    return out


def _parse_csv(text: str) -> Parsed:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise FormatError("This file is empty.")
    header = [h.strip() for h in rows[0]]
    body = [r for r in rows[1:] if any(cell.strip() for cell in r)]
    _too_many(len(body))
    if header[: len(BITWARDEN_HEADER)] == BITWARDEN_HEADER:
        out = Parsed("bitwarden_csv", [], [])
        for i, row in enumerate(body):
            rec = dict(zip(header, row, strict=False))
            if rec.get("type", "").strip() != "login":
                out.rejected.append(
                    Rejected(i, rec.get("name") or "(untitled)", "Not a login item.")
                )
                continue
            _candidate(
                i,
                rec.get("name", ""),
                [rec.get("login_uri", "")],
                rec.get("login_username", ""),
                rec.get("login_password", ""),
                out,
            )
        return out

    lowered = [h.lower() for h in header]
    cols = {
        key: next((i for i, h in enumerate(lowered) if h in names), None)
        for key, names in _ALIASES.items()
    }
    if cols["password"] is None or cols["url"] is None or cols["username"] is None:
        raise FormatError("Couldn't find website, username and password columns in this CSV.")
    out = Parsed("csv", [], [])
    for i, row in enumerate(body):

        def cell(key: str, row: list[str] = row) -> str:
            idx = cols[key]
            return row[idx] if idx is not None and idx < len(row) else ""

        # 1Password CSVs may hold several URLs in one cell, separated by commas or newlines.
        urls = [u for u in re.split(r"[\s,]+", cell("url")) if u]
        _candidate(i, cell("title"), urls, cell("username"), cell("password"), out)
    return out


def _parse_backup(doc: dict, passphrase: str | None) -> Parsed:
    if not passphrase:
        raise FormatError("Enter the passphrase for this JobApplier backup.")
    try:
        payload = backup.open_backup(doc, passphrase)
    except backup.BackupError as exc:
        raise FormatError(str(exc)) from exc
    accounts = payload.get("accounts")
    if not isinstance(accounts, list):
        raise FormatError("This backup file is damaged.")
    _too_many(len(accounts))
    out = Parsed("jobapplier_backup", [], [])
    for i, a in enumerate(accounts):
        if isinstance(a, dict):
            _candidate(
                i,
                str(a.get("company") or ""),
                [str(a.get("domain") or "")],
                str(a.get("username") or ""),
                str(a.get("password") or ""),
                out,
            )
    return out


def parse(data: bytes, passphrase: str | None = None) -> Parsed:
    if len(data) > MAX_FILE_BYTES:
        raise FormatError("This file is too large.")
    if data[:2] == b"PK":
        return _parse_1pux(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FormatError("Couldn't read this file. Use a CSV, JSON or .1pux export.") from exc
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            doc = json.loads(stripped)
        except ValueError as exc:
            raise FormatError("This JSON file is damaged.") from exc
        if backup.is_backup(doc):
            return _parse_backup(doc, passphrase)
        if isinstance(doc, dict):
            return _parse_bitwarden_json(doc)
        raise FormatError("This doesn't look like a supported export.")
    return _parse_csv(text)


@dataclass
class ExportRow:
    company: str
    domain: str
    username: str
    password: str


def _safe_text(value: str) -> str:
    """Neutralise spreadsheet formulas in descriptive columns. Usernames and passwords are
    written exactly, since altering them would break the logins."""
    return f"'{value}" if value[:1] in {"=", "+", "-", "@", "\t", "\r"} else value


def to_csv(rows: list[ExportRow], flavor: str) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    if flavor == "bitwarden":
        writer.writerow(BITWARDEN_HEADER)
        for r in rows:
            writer.writerow(
                [
                    "",
                    "",
                    "login",
                    _safe_text(r.company),
                    "",
                    "",
                    "0",
                    f"https://{r.domain}",
                    r.username,
                    r.password,
                    "",
                ]
            )
    else:
        writer.writerow(GENERIC_HEADER)
        for r in rows:
            writer.writerow(
                [_safe_text(r.company), f"https://{r.domain}", r.username, r.password, ""]
            )
    return buffer.getvalue()
