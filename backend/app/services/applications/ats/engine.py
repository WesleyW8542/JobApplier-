"""Drive an employer application form in a private, headless browser.

Two network modes:

* **Practice** (``live=False``, the default while ``EMPLOYER_SUBMISSION`` is off): every
  request is answered inside the browser. Navigations to the posting's host get a local
  copy of that system's form (``replicas/``); everything else is blocked. Nothing leaves
  the machine, so "submitting" only reaches the copy.
* **Live** (``live=True``): pages load from the real system. Previews only read (plus the
  read-only form queries in ``_READ_POSTS``). Submissions send data only to the recognized
  system, its upload storage and its CAPTCHA provider. Page navigations stay on the
  system's hosts and private network addresses are always refused.

Safety rules the engine keeps in both modes:

* A security check or CAPTCHA challenge is never solved or bypassed. The run stops with
  ``NeedsHuman`` and the user finishes in their own browser.
* The submit button is pressed only when ``submit=True`` and nothing required is missing.
* Passwords are typed straight from the vault into password fields; they are never part
  of the questions, the plan, screenshots' metadata, logs or errors.
"""

import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, FilePayload, Page, Route, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from app.services.applications.ats import page as form
from app.services.applications.ats.planning import Planned, Question
from app.services.applications.ats.targets import Target, detect

REPLICAS = Path(__file__).parent / "replicas"
_MAX_PAGES = 10

# Hosts a live run may load pages from, or send data to, per system.
_ATS_HOSTS = {
    "greenhouse": (r"(^|\.)greenhouse\.io$",),
    "lever": (r"(^|\.)lever\.co$",),
    "ashby": (r"(^|\.)ashbyhq\.com$", r"(^|\.)ashbyprd\.com$"),
    "workday": (r"\.myworkdayjobs\.com$", r"(^|\.)myworkday\.com$", r"(^|\.)workday\.com$"),
}
# Read-only endpoints some systems call with POST just to render the form (Ashby's page
# loads its questions from a GraphQL query). Allowed during previews too.
_READ_POSTS = {"ashby": (r"^/api/non-user-graphql",)}
# Upload storage and CAPTCHA widgets used while submitting. Loading a CAPTCHA widget is not
# solving it: a visible challenge still stops the run and hands over to the user.
_SUBMIT_HOSTS = (
    r"(^|\.)amazonaws\.com$",
    r"(^|\.)google\.com$",
    r"(^|\.)gstatic\.com$",
    r"(^|\.)recaptcha\.net$",
    r"(^|\.)hcaptcha\.com$",
)
_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; form-action 'none'; base-uri 'none'"
)

_SECURITY_CHECK = (
    '[data-automation-id="cloudflare_error"], #challenge-form, #cf-challenge-running, '
    'iframe[src*="challenges.cloudflare.com"], [data-ja-security-check]'
)
_CAPTCHA_CHALLENGE = (
    'iframe[src*="recaptcha/api2/bframe"], iframe[src*="recaptcha/enterprise/bframe"], '
    'iframe[src*="hcaptcha.com"][src*="challenge"], [data-ja-captcha]'
)
_ERRORS = (
    '[role="alert"], .error, .error-message, [class*="error-message" i], '
    '[data-automation-id="errorMessage"], [class*="_error_" i]'
)


class EngineError(Exception):
    """The run failed. The message is safe to show the user."""


class NeedsHuman(Exception):
    """The site asked for something only the user may do (security check, CAPTCHA,
    email verification, a sign-in problem)."""

    def __init__(self, reason: str, message: str, screenshot: bytes | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.screenshot = screenshot


@dataclass(frozen=True)
class Login:
    username: str
    password: str = field(repr=False)
    new: bool  # create the account rather than sign in


@dataclass
class FormRun:
    planned: list[Planned]
    screenshot: bytes
    submitted: bool = False
    confirmation: str | None = None
    note: str | None = None  # e.g. "sign_in_first" for Workday previews

    @property
    def missing(self) -> list[Planned]:
        return [p for p in self.planned if p.missing]


Decide = Callable[[list[Question]], list[Planned]]
AccountFor = Callable[[], Login]


# ---- network policy ------------------------------------------------------------------------


def _private(host: str) -> bool:
    if host in {"localhost", ""} or host.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return not address.is_global


def _matches(host: str, patterns) -> bool:
    return any(re.search(p, host) for p in patterns)


def _router(target: Target, live: bool, replica: str, *, submit: bool = False):
    def handle(route: Route) -> None:
        request = route.request
        host = (urlsplit(request.url).hostname or "").lower()
        if not live:
            if (
                request.is_navigation_request()
                and request.method == "GET"
                and host == target.host
                and request.frame.parent_frame is None
            ):
                route.fulfill(
                    content_type="text/html; charset=utf-8",
                    body=replica,
                    headers={"Content-Security-Policy": _CSP},
                )
            else:
                route.abort()
            return
        if urlsplit(request.url).scheme not in {"https", "data", "blob"} or _private(host):
            route.abort()
            return
        own = _matches(host, _ATS_HOSTS[target.kind])
        if request.is_navigation_request() and request.frame.parent_frame is None and not own:
            route.abort()
            return
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            path = urlsplit(request.url).path
            reading = own and any(re.match(p, path) for p in _READ_POSTS.get(target.kind, ()))
            sending = submit and (own or _matches(host, _SUBMIT_HOSTS))
            if not (reading or sending):
                route.abort()
                return
        route.continue_()

    return handle


def replica_html(kind: str) -> str:
    return (REPLICAS / f"{kind}.html").read_text(encoding="utf-8")


# ---- page helpers --------------------------------------------------------------------------


def _visible(page: Page, selector: str) -> bool:
    try:
        return page.locator(selector).filter(visible=True).count() > 0
    except Error:
        return False


def _check_blockers(page: Page) -> None:
    if _visible(page, _SECURITY_CHECK) or page.title().strip().casefold() == "just a moment...":
        raise NeedsHuman(
            "security_check",
            "The site showed a security check for automated browsers. JobApplier never gets "
            "around these: open the job and apply in your own browser.",
            page.screenshot(full_page=True),
        )
    if _visible(page, _CAPTCHA_CHALLENGE):
        raise NeedsHuman(
            "captcha",
            "The site asked for a CAPTCHA. JobApplier never solves these: open the job and "
            "finish the application in your own browser.",
            page.screenshot(full_page=True),
        )


def _page_errors(page: Page) -> list[str]:
    texts = []
    for text in page.locator(_ERRORS).filter(visible=True).all_inner_texts()[:5]:
        text = " ".join(text.split())
        if text and text not in texts:
            texts.append(text[:160])
    return texts[:3]


def _wait_for_text(page: Page, pattern: re.Pattern, timeout_ms: int, before: str) -> str | None:
    """Wait for a success message that wasn't on the page before submitting: job
    descriptions often contain phrases like "applications received"."""
    baseline = len(pattern.findall(before))
    deadline = timeout_ms
    while deadline > 0:
        body = page.locator("body").inner_text()
        found = pattern.findall(body)
        if len(found) > baseline:
            return found[-1]
        if _visible(page, _CAPTCHA_CHALLENGE) or _visible(page, _SECURITY_CHECK):
            _check_blockers(page)
        page.wait_for_timeout(250)
        deadline -= 250
    return None


def _click_text(page: Page, selector: str, pattern: str) -> bool:
    button = page.locator(selector).filter(has_text=re.compile(pattern, re.I)).filter(visible=True)
    if button.count():
        button.first.click()
        return True
    return False


# ---- adapters ------------------------------------------------------------------------------

_SUCCESS = re.compile(
    r"thank you for (?:applying|your application)|application (?:was |has been )?"
    r"(?:submitted|received)|we(?:'|’)ve received your application|successfully submitted",
    re.IGNORECASE,
)


class Adapter:
    kind = ""
    submit_selector = 'button[type="submit"], input[type="submit"]'
    submit_text = r"submit"

    def open(self, page: Page, target: Target, *, submit: bool, account: AccountFor | None):
        page.goto(target.apply_url, wait_until="domcontentloaded")
        page.wait_for_timeout(300)

    def next_page(self, page: Page) -> bool:
        return False

    def submit(self, page: Page) -> None:
        if not _click_text(page, self.submit_selector, self.submit_text):
            raise EngineError("Couldn't find the form's submit button.")


class Greenhouse(Adapter):
    kind = "greenhouse"
    submit_text = r"submit application|^\s*submit\s*$"

    def open(self, page, target, *, submit, account):
        super().open(page, target, submit=submit, account=account)
        if not _visible(page, "#application-form, #application_form, form"):
            _click_text(page, "button, a", r"^\s*apply")


class Lever(Adapter):
    kind = "lever"
    submit_selector = '#btn-submit, button[type="submit"]'
    submit_text = r"submit application|^\s*submit\s*$"


class Ashby(Adapter):
    kind = "ashby"
    submit_selector = "button"
    submit_text = r"submit application"

    def open(self, page, target, *, submit, account):
        super().open(page, target, submit=submit, account=account)
        if not _visible(page, "form, [class*='application-form']"):
            _click_text(page, "a, button, [role=tab]", r"^\s*application\s*$")


class Workday(Adapter):
    """Job page → Apply → Apply Manually → create an account or sign in → a wizard of
    pages, each saved with "Save and Continue", ending on a review page with Submit.

    Signing in sends data to the employer, so previews stop at the sign-in page."""

    kind = "workday"
    _NEXT = '[data-automation-id="pageFooterNextButton"], [data-automation-id="bottom-navigation-next-button"]'  # noqa: E501
    submit_selector = _NEXT
    submit_text = r"^\s*submit\s*$"

    def open(self, page, target, *, submit, account):
        page.goto(target.apply_url, wait_until="domcontentloaded")
        _check_blockers(page)
        page.locator('[data-automation-id="adventureButton"]').first.click()
        manual = page.locator('[data-automation-id="applyManually"]')
        manual.first.wait_for(state="visible")
        manual.first.click()
        page.locator(
            '[data-automation-id="signInLink"], [data-automation-id="createAccountLink"], '
            '[data-automation-id="email"]'
        ).first.wait_for(state="visible")
        if not submit:
            raise _StopForPreview
        if account is None:
            raise EngineError("Workday needs an account, and the vault isn't available.")
        login = account()
        if login.new:
            if _visible(page, '[data-automation-id="createAccountLink"]'):
                page.locator('[data-automation-id="createAccountLink"]').first.click()
            page.locator('[data-automation-id="email"]').fill(login.username)
            page.locator('[data-automation-id="password"]').fill(login.password)
            page.locator('[data-automation-id="verifyPassword"]').fill(login.password)
            box = page.locator('[data-automation-id="createAccountCheckbox"]')
            if box.count():
                box.check(force=True)
            page.locator('[data-automation-id="createAccountSubmitButton"]').click()
        else:
            if _visible(page, '[data-automation-id="signInLink"]'):
                page.locator('[data-automation-id="signInLink"]').first.click()
            page.locator('[data-automation-id="email"]').fill(login.username)
            page.locator('[data-automation-id="password"]').fill(login.password)
            page.locator('[data-automation-id="signInSubmitButton"]').click()
        page.wait_for_timeout(400)
        body = page.locator("body").inner_text()
        if re.search(r"verify your (?:email|account)|verification (?:email|link)", body, re.I):
            raise NeedsHuman(
                "verify_email",
                "Workday sent a verification email. Open it, confirm the account, then press "
                "Retry here.",
                page.screenshot(full_page=True),
            )
        if _page_errors(page) and not _visible(page, self._NEXT):
            raise NeedsHuman(
                "sign_in",
                "Workday didn't accept the saved login for this employer. Check it under "
                "Accounts, then press Retry.",
                page.screenshot(full_page=True),
            )
        page.locator(self._NEXT).first.wait_for(state="visible")

    def next_page(self, page):
        button = page.locator(self._NEXT).filter(visible=True)
        if not button.count() or re.fullmatch(r"\s*submit\s*", button.first.inner_text(), re.I):
            return False
        header = page.locator('[data-automation-id="pageHeader"]').filter(visible=True)
        marker = header.first.inner_text() if header.count() else ""
        button.first.click()
        page.wait_for_function(
            """marker => {
                const h = [...document.querySelectorAll('[data-automation-id="pageHeader"]')]
                    .find((el) => el.offsetParent);
                return !h || h.innerText !== marker;
            }""",
            arg=marker,
        )
        page.wait_for_timeout(200)
        return True


class _StopForPreview(Exception):
    pass


ADAPTERS: dict[str, type[Adapter]] = {
    "greenhouse": Greenhouse,
    "lever": Lever,
    "ashby": Ashby,
    "workday": Workday,
}


# ---- the run -------------------------------------------------------------------------------


def run(
    target: Target,
    decide: Decide,
    resume: FilePayload | None,
    *,
    submit: bool,
    live: bool,
    account: AccountFor | None = None,
    replica: str | None = None,
    timeout_ms: int | None = None,
    confirm_plan: Callable[[list[Planned]], bool] | None = None,
) -> FormRun:
    """Open the form, fill what the plan allows and, when ``submit`` is set and nothing
    required is missing, submit it and wait for the confirmation."""
    adapter = ADAPTERS[target.kind]()
    html = replica if replica is not None else replica_html(target.kind)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(timeout=15_000)
            try:
                context = browser.new_context(
                    service_workers="block",
                    accept_downloads=False,
                    locale="en-US",
                    viewport={"width": 1280, "height": 1600},
                )
                context.route("**/*", _router(target, live, html, submit=submit))
                page = context.new_page()
                page.set_default_timeout(timeout_ms or (20_000 if live else 4_000))
                return _drive(
                    page, adapter, target, decide, resume, submit, account, live, confirm_plan
                )
            finally:
                browser.close()
    except (NeedsHuman, EngineError):
        raise
    except PlaywrightTimeout as exc:
        raise EngineError("The application page didn't respond in time. Try again later.") from exc
    except Error as exc:
        raise EngineError(
            "The browser couldn't finish the application page. Check that Playwright "
            "Chromium is installed, then retry."
        ) from exc


def _drive(page, adapter, target, decide, resume, submit, account, live, confirm_plan) -> FormRun:
    try:
        adapter.open(page, target, submit=submit, account=account)
    except _StopForPreview:
        return FormRun([], page.screenshot(full_page=True), note="sign_in_first")
    _check_blockers(page)
    if live and detect(page.url) != target:
        raise NeedsHuman(
            "target_changed", "The employer redirected to a different page. Review it manually."
        )

    planned: list[Planned] = []
    for _ in range(_MAX_PAGES):
        questions = form.read_questions(page)
        if live and not questions:
            raise EngineError("The employer application form could not be found. Open it manually.")
        page_plan = decide(questions)
        if live and confirm_plan is not None and not confirm_plan(page_plan):
            return FormRun(page_plan, page.screenshot(full_page=True), note="preview_changed")
        for entry in form.fill(page, page_plan, resume):
            entry.source, entry.value, entry.fix = "missing", None, "fill"
        planned.extend(page_plan)
        if any(p.missing for p in page_plan):
            return FormRun(planned, page.screenshot(full_page=True))
        if not adapter.next_page(page):
            break
        _check_blockers(page)
    else:
        raise EngineError("The application had more pages than expected.")

    shot = page.screenshot(full_page=True)
    if live and detect(page.url) != target:
        raise NeedsHuman(
            "target_changed", "The employer redirected to a different page. Review it manually."
        )
    if not submit:
        return FormRun(planned, shot)

    if confirm_plan is not None and not confirm_plan(planned):
        return FormRun(planned, shot, note="preview_changed")

    before = page.locator("body").inner_text()
    adapter.submit(page)
    confirmation = _wait_for_text(page, _SUCCESS, 30_000 if live else 3_000, before)
    if confirmation is None:
        _check_blockers(page)
        errors = _page_errors(page)
        detail = f" The page said: {' / '.join(errors)}" if errors else ""
        raise EngineError(f"The form didn't confirm the submission.{detail}"[:300])
    return FormRun(planned, page.screenshot(full_page=True), True, confirmation)
