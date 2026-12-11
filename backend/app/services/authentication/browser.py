"""Drive the trusted practice portal. No portal traffic reaches the network."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from html import escape
from urllib.parse import parse_qs

from anyio import from_thread
from playwright.sync_api import Error, Page, Route, StorageState, sync_playwright

from app.services.authentication.practice_site import ORIGIN, SENDER, SESSION_COOKIE, PracticePortal
from app.services.credentials.schemas import CredentialOut
from app.services.email.verification import registration_code

_FORMS = {
    "register": """
      <form action="/register" method="post">
        <label>Practice username <input name="username"></label>
        <label>Practice password <input name="password" type="password"></label>
        <button>Register practice account</button>
      </form>
    """,
    "login": """
      <form action="/login" method="post">
        <label>Practice username <input name="username"></label>
        <label>Practice password <input name="password" type="password"></label>
        <button>Sign in to practice portal</button>
      </form>
    """,
    "verify": """
      <form action="/verify" method="post">
        <label>Registration code <input name="code"></label>
        <button>Verify practice email</button>
      </form>
    """,
}


@dataclass(frozen=True)
class PortalResult:
    status: str
    state: StorageState | None = None


def _serve(portal: PracticePortal, route: Route) -> None:
    request = route.request
    if not request.is_navigation_request():
        route.abort()
        return
    if request.method == "GET" and request.url == f"{ORIGIN}/":
        cookie = request.header_value("cookie") or ""
        cookies = dict(part.strip().split("=", 1) for part in cookie.split(";") if "=" in part)
        status = portal.landing(cookies.get(SESSION_COOKIE, ""))
    elif request.method == "POST" and request.url in {
        f"{ORIGIN}/register",
        f"{ORIGIN}/login",
        f"{ORIGIN}/verify",
    }:
        if portal.challenge is not None:
            status = portal.challenge
        else:
            form = parse_qs(request.post_data or "", max_num_fields=4)
            username = form.get("username", [""])[0]
            password = form.get("password", [""])[0]
            if request.url.endswith("/register"):
                status = portal.register(username, password)
            elif request.url.endswith("/login"):
                status = portal.login(username, password)
            else:
                status = portal.verify(form.get("code", [""])[0])
    else:
        route.abort()
        return

    headers = {
        "Content-Security-Policy": "default-src 'none'; form-action 'self'; base-uri 'none'",
        "Cache-Control": "no-store",
    }
    if request.method == "POST" and status == "signed_in" and portal.session:
        headers["Set-Cookie"] = (
            f"{SESSION_COOKIE}={portal.session}; Path=/; Secure; HttpOnly; "
            "SameSite=Strict; Max-Age=1200"
        )
    route.fulfill(
        content_type="text/html; charset=utf-8",
        headers=headers,
        body=(
            f'<!doctype html><html lang="en"><title>Practice portal</title>'
            f'<main data-portal-state="{escape(status)}"><h1>Practice portal</h1>'
            f"{_FORMS.get(status, '')}</main></html>"
        ),
    )


def _status(page: Page) -> str:
    return (
        page.locator("[data-portal-state]").get_attribute("data-portal-state") or "needs_attention"
    )


def _advance(
    portal: PracticePortal,
    page: Page,
    credentials_for: Callable[[str], CredentialOut | None],
    allow_registration: bool,
) -> str:
    status = _status(page)
    if status == "signed_in":
        return "reused"
    if status not in {"register", "login"}:
        return status
    if status == "register" and not allow_registration:
        return "authorization_required"
    credentials = credentials_for(status)
    if credentials is None:
        return "manual_account"
    page.get_by_label("Practice username").fill(credentials.username)
    page.get_by_label("Practice password").fill(credentials.password)
    label = "Register practice account" if status == "register" else "Sign in to practice portal"
    page.get_by_role("button", name=label).click()
    page.wait_for_url(f"{ORIGIN}/{status}")

    status = _status(page)
    if status != "verify":
        return status
    if portal.started_at is None or portal.verification_expires is None:
        return "awaiting_verification"
    code = from_thread.run(
        partial(
            registration_code,
            portal.mailbox,
            recipient=portal.username,
            sender=SENDER,
            started_at=portal.started_at,
            expires_at=portal.verification_expires,
        )
    )
    if code is None:
        return "awaiting_verification"
    page.get_by_label("Registration code").fill(code)
    page.get_by_role("button", name="Verify practice email").click()
    page.wait_for_url(f"{ORIGIN}/verify")
    return _status(page)


def run_practice(
    portal: PracticePortal,
    state: StorageState | None,
    credentials_for: Callable[[str], CredentialOut | None],
    allow_registration: bool,
) -> PortalResult:
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(timeout=10_000)
            try:
                context = browser.new_context(
                    storage_state=state,
                    service_workers="block",
                    accept_downloads=False,
                )
                context.route("**/*", lambda route: _serve(portal, route))
                page = context.new_page()
                page.set_default_timeout(3_000)
                page.goto(f"{ORIGIN}/")
                status = _advance(portal, page, credentials_for, allow_registration)
                storage = context.storage_state() if status in {"signed_in", "reused"} else None
                return PortalResult(status, storage)
            finally:
                browser.close()
    except Error:
        return PortalResult("browser_failed")
