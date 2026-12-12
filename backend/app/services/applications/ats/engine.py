"""Drive an employer application form in a private, headless browser.

Two network modes:

* **Practice** (``live=False``, the default while ``EMPLOYER_SUBMISSION`` is off): every
  request is answered inside the browser. Navigations to the posting's host get a local
  copy of that system's form (``replicas/``); everything else is blocked. Nothing leaves
  the machine, so "submitting" only reaches the copy.
* **Live** (``live=True``): pages load from the real system. Greenhouse, Lever and Ashby
  previews only read (plus the read-only form queries in ``_READ_POSTS``). Workday and other
  employer sites need an account first, so their previews may sign in, create the account
  and save form pages on the employer's own domain, but never press the final Submit.
  Submissions send data only to the employer's system, its upload storage and its CAPTCHA
  provider. Page navigations stay on the employer's domains and private network addresses
  are always refused.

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
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Error, FilePayload, Page, Route, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from app.models.base import utcnow
from app.services.applications.ats import page as form
from app.services.applications.ats.planning import Planned, Question
from app.services.applications.ats.targets import Target, detect, site_of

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


@dataclass(frozen=True)
class Verification:
    """A verification link or code from the user's mailbox. Never logged or shown."""

    code: str | None = field(default=None, repr=False)
    link: str | None = field(default=None, repr=False)


@dataclass
class Accounts:
    """How a run gets employer-site logins. ``login(host)`` returns the saved login for that
    host, or a new one (``new=True``) to register with. ``verification(sites, since)`` looks
    in the user's mailbox for a verification email from any employer domain the run has
    been on. ``signed_in(host)`` marks the saved login as working."""

    login: Callable[[str], Login]
    verification: Callable[[frozenset[str], datetime], Verification | None] = (
        lambda sites, since: None
    )
    signed_in: Callable[[str], None] = lambda host: None


Decide = Callable[[list[Question]], list[Planned]]
AccountFor = Accounts | Callable[[], Login]


def _accounts(account: AccountFor | None) -> Accounts | None:
    if account is None or isinstance(account, Accounts):
        return account
    return Accounts(login=lambda host: account())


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


class _Scope:
    """The employer domains an employer-site run may navigate to and send data to. It starts
    with the posting's own domain; following the employer's Apply link adds where it led."""

    def __init__(self, target: Target) -> None:
        self.sites = {site_of(target.host)}
        self.following = False

    def allows(self, host: str) -> bool:
        return site_of(host) in self.sites


def _router(
    target: Target, live: bool, replica: str, *, submit: bool = False, scope: _Scope | None = None
):
    accounts = target.kind in {"workday", "site"}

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
        if target.kind == "site":
            own = scope is not None and scope.allows(host)
        else:
            own = _matches(host, _ATS_HOSTS[target.kind])
        if request.is_navigation_request() and request.frame.parent_frame is None and not own:
            if not (scope is not None and scope.following):
                route.abort()
                return
            scope.sites.add(site_of(host))  # the employer's own Apply link led here
            own = True
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            path = urlsplit(request.url).path
            # Account sign-in and multi-page saves write to the employer before Submit.
            reading = own and (
                accounts or any(re.match(p, path) for p in _READ_POSTS.get(target.kind, ()))
            )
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
    decide: Decide | None = None
    scope: _Scope | None = None
    live = False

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
        if not submit and not self.live:
            raise _StopForPreview  # practice previews never touch the vault
        if account is None:
            raise EngineError("Workday needs an account, and the vault isn't available.")
        since = utcnow()
        login = account.login(target.host)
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
        _check_blockers(page)
        body = page.locator("body").inner_text()
        if _VERIFY_TEXT.search(body) and not _visible(page, self._NEXT):
            sites = frozenset({site_of(target.host)})
            if not getattr(self, "_verified", False) and _verify(page, account, sites, since):
                self._verified = True
                return self.open(page, target, submit=submit, account=account)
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
        account.signed_in(target.host)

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


_VERIFY_TEXT = re.compile(
    r"verify your (?:e-?mail|account)|verification (?:e-?mail|code|link)|confirm your "
    r"(?:e-?mail|account)|check your (?:e-?mail|inbox)|activate your account|"
    r"we(?:'|’)ve sent (?:you )?(?:an? )?(?:e-?mail|code|link)|enter the code|"
    r"(?:verify|confirm) your identity|we (?:just )?sent (?:you )?(?:an? )?(?:e-?mail|code|pin|"
    r"verification|one-time)|one-time (?:pass)?code|(?:pin|security|access) code",
    re.IGNORECASE,
)
_EXISTS = re.compile(
    r"already (?:exists|registered|in use|taken|associated)|account (?:already )?exists|"
    r"you already have an account",
    re.IGNORECASE,
)
_CLICKABLE = "button, input[type=submit], input[type=button], [role=button], a"
_LOGIN_FIELDS = (
    "input[type=email], input[autocomplete=username], input[autocomplete=email], "
    "input[name*=email i], input[id*=email i], input[name*=user i], input[id*=user i], "
    "input[name*=login i], input[id*=login i]"
)
_CODE_FIELDS = (
    "input[autocomplete=one-time-code], input[name*=code i], input[id*=code i], "
    "input[name*=otp i], input[id*=otp i], input[aria-label*=code i], input[placeholder*=code i]"
)
# Counts the visible answerable controls outside page chrome (search boxes don't count).
_FORM_SIZE = r"""() => {
  const shown = (el) => { const b = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return (b.width > 0 || b.height > 0) && s.visibility !== 'hidden' && s.display !== 'none'; };
  const els = [...document.querySelectorAll('input, textarea, select')].filter((el) =>
    shown(el) && !el.closest('header, nav, footer') &&
    !['hidden', 'search', 'submit', 'button', 'password', 'image', 'reset'].includes(el.type) &&
    el.maxLength !== 1 && el.autocomplete !== 'one-time-code' &&
    !/search|keyword|query|otp|code/i.test(
      (el.name || '') + (el.id || '') + (el.placeholder || '')));
  return { fields: els.length, file: els.some((el) => el.type === 'file') };
}"""


def _settle(page: Page) -> None:
    try:
        page.wait_for_load_state("domcontentloaded", timeout=15_000)
        page.wait_for_load_state("networkidle", timeout=4_000)
    except PlaywrightTimeout:
        pass
    page.wait_for_timeout(300)


def _has_form(page: Page) -> bool:
    if _visible(page, "input[type=password]"):
        return False
    size = page.evaluate(_FORM_SIZE)
    return size["fields"] >= 4 or (size["file"] and size["fields"] >= 2)


def _fill_all(page: Page, selector: str, value: str) -> int:
    fields = page.locator(selector).filter(visible=True)
    count = fields.count()
    for index in range(count):
        if fields.nth(index).get_attribute("type") not in {"checkbox", "radio", "hidden"}:
            fields.nth(index).fill(value)
    return count


def _asks_for_code(page: Page) -> bool:
    """A verification prompt: its wording, or a code box (one field, or one per digit)."""
    if _has_form(page):
        return False
    if _VERIFY_TEXT.search(page.locator("body").inner_text()):
        return True
    return bool(
        page.locator(_CODE_FIELDS).filter(visible=True).count()
        or page.locator('input[maxlength="1"]').filter(visible=True).count() >= 4
    )


def _await_login(page: Page, *, seconds: int = 20) -> None:
    """Single-page sign-ins (Oracle, Eightfold) swap in the form or a code prompt a few
    seconds after Next: wait for one of them before deciding the login went nowhere."""
    for _ in range(seconds * 2):
        if _has_form(page) or _asks_for_code(page) or _page_errors(page):
            return
        page.wait_for_timeout(500)


def _verify(page: Page, accounts: Accounts, sites: frozenset[str], since: datetime) -> bool:
    """Finish an email verification from the user's mailbox: type the code, or open the
    link (only links on the employer's own domains are ever returned). Polls ~90 s."""
    found = None
    for attempt in range(10):
        found = accounts.verification(sites, since)
        if found is not None:
            break
        if attempt < 9:
            page.wait_for_timeout(10_000)
    if found is None:
        return False
    if found.code:
        digits = page.locator('input[maxlength="1"]').filter(visible=True)
        box = page.locator(_CODE_FIELDS).filter(visible=True)
        if digits.count() == len(found.code):  # one box per digit
            for index, digit in enumerate(found.code):
                digits.nth(index).fill(digit)
            box = None
        elif not box.count():
            box = page.locator("input[type=text], input[type=tel], input:not([type])").filter(
                visible=True
            )
            if box.count() != 1:
                return False
        if box is not None:
            box.first.fill(found.code)
        _click_text(page, _CLICKABLE, r"^\s*(verify|confirm|continue|submit|next)\b")
    elif found.link:
        if site_of(urlsplit(found.link).hostname or "") not in sites:
            return False
        page.goto(found.link, wait_until="domcontentloaded")
    _settle(page)
    return True


_LOGIN_WORDS = re.compile(
    r"(?:log|sign) ?in|create (?:an |your )?account|authenticat|(?:use|using|enter) your e-?mail|"
    r"get started|candidate (?:home|profile)",
    re.IGNORECASE,
)
# Fields meant to catch bots ("honeypot", "leave this blank"): never filled.
_TRAP = re.compile(r"honey ?pot|leave (?:this )?(?:field )?(?:blank|empty)|do not fill", re.I)


def _email_first(page: Page) -> bool:
    """A sign-in page that asks for the email first and the password (or a code) after."""
    if _has_form(page):
        return False
    email = page.locator(
        "input[type=email], input[autocomplete=email], input[autocomplete=username], "
        "input[name*=email i], input[id*=email i]"
    ).filter(visible=True)
    return email.count() >= 1 and bool(_LOGIN_WORDS.search(page.locator("body").inner_text()))


class Site(Adapter):
    """Any employer's own careers site, read with the general form reader: the job page,
    its Apply button, an account when the site requires one, then the form (one or more
    pages) and its final Submit button."""

    kind = "site"
    submit_selector = _CLICKABLE
    submit_text = (
        r"^\s*(submit( (my|your))?( application)?|send( my)? application|"
        r"complete( my)? application|finish( application)?|apply)\s*$"
    )
    _APPLY = (
        r"^\s*(apply( now| online| today)?|apply for (this|the) (job|position|role)|"
        r"(start|begin)( your)? application|(sign|log) ?in to apply|i'?m interested)"
        r"\s*[›»>→]?\s*$"
    )
    _NEXT = r"^\s*(next|continue|save (and|&) continue|next step|proceed)\s*(>|›|→)?\s*$"

    def open(self, page, target, *, submit, account):
        self._go(page, target.apply_url)  # postings often redirect to another employer domain
        signed_in = applied = False
        for _ in range(6):
            _check_blockers(page)
            if _visible(page, "input[type=password]") or (applied and _email_first(page)):
                if signed_in:
                    raise NeedsHuman(
                        "sign_in",
                        "The employer's sign-in page didn't lead to the application form. "
                        "Open it and apply there; the shared password is under Accounts.",
                        page.screenshot(full_page=True),
                    )
                page = self._account(page, target, account)
                signed_in = True
                if not _has_form(page):
                    self._go(page, target.apply_url)
                    applied = False
                continue
            if _has_form(page):
                return page
            following = self._apply(page)
            applied = True
            if following is None:
                raise EngineError(
                    "Couldn't find an Apply button or application form on the employer's page. "
                    "Open it and apply there."
                )
            page = following
        raise EngineError("The employer's site kept changing pages. Open it and apply there.")

    def _go(self, page: Page, url: str) -> None:
        self.scope.following = True
        try:
            page.goto(url, wait_until="domcontentloaded")
        finally:
            self.scope.following = False
        _settle(page)

    def _apply(self, page: Page) -> Page | None:
        button = (
            page.locator(_CLICKABLE)
            .filter(has_text=re.compile(self._APPLY, re.I))
            .filter(visible=True)
        )
        if not button.count():
            return None
        button = button.first
        href = button.get_attribute("href") if button.evaluate("el => el.tagName") == "A" else None
        before = list(page.context.pages)
        self.scope.following = True
        try:
            if href and not href.startswith(("javascript:", "#", "mailto:")):
                page.goto(urljoin(page.url, href), wait_until="domcontentloaded")
            else:
                button.click()
                page.wait_for_timeout(1_500)
            opened = [p for p in page.context.pages if p not in before]
            if opened:
                page = opened[-1]
            _settle(page)
        finally:
            self.scope.following = False
        return page

    def _account(self, page: Page, target: Target, account: Accounts | None) -> Page:
        host = (urlsplit(page.url).hostname or target.host).lower()
        if account is None:
            raise NeedsHuman(
                "sign_in",
                "This employer site needs an account, and JobApplier can't open your vault.",
                page.screenshot(full_page=True),
            )
        since = utcnow()
        login = account.login(host)
        if not _visible(page, "input[type=password]"):
            self._email_step(page, login)  # "enter your email to sign in or create one"
            _check_blockers(page)
        if not _visible(page, "input[type=password]"):
            pass  # no password on this site: a code by email, or straight to the form
        elif login.new and page.locator("input[type=password]").filter(visible=True).count() > 1:
            self._register(page, login)  # the email step led to "create your account"
        elif login.new and _click_text(
            page, _CLICKABLE, r"^\s*(create (an |new )?account|sign ?up|register|new user|join)"
        ):
            _settle(page)
            self._register(page, login)
            body = page.locator("body").inner_text()
            if _EXISTS.search(body):
                _click_text(page, _CLICKABLE, r"^\s*(sign|log) ?in")
                _settle(page)
                self._sign_in(page, login)
        else:
            self._sign_in(page, login)
        _check_blockers(page)
        _await_login(page)
        if _asks_for_code(page):
            verified = _verify(page, account, frozenset(self.scope.sites), since)
            _await_login(page, seconds=10)
            still = _asks_for_code(page)
            if not verified or (still and not _visible(page, "input[type=password]")):
                raise NeedsHuman(
                    "verify_email",
                    "The employer sent a verification email. Open it, confirm the account, "
                    "then press Retry here.",
                    page.screenshot(full_page=True),
                )
            if _visible(page, "input[type=password]"):
                self._sign_in(page, login)
        if _visible(page, "input[type=password]") and _page_errors(page):
            raise NeedsHuman(
                "sign_in",
                "The employer site didn't accept the saved login. Check it under Accounts, or "
                "reset the password on the site and save the new one there.",
                page.screenshot(full_page=True),
            )
        account.signed_in(host)
        return page

    def _email_step(self, page: Page, login: Login) -> None:
        _fill_all(page, _LOGIN_FIELDS, login.username)
        self._fill_extra(page)
        if not _click_text(
            page, _CLICKABLE, r"^\s*(continue|next|submit|sign ?in|log ?in|get started)\b"
        ):
            raise EngineError("Couldn't find the employer's continue button after the email.")
        _settle(page)

    def _fill_extra(self, page: Page) -> None:
        """Other fields on an account page (names, required terms boxes) from the plan."""
        if self.decide is None:
            return
        questions = [
            q for q in form.read_questions(page)
            if not re.search(r"user ?name|e-?mail|password|log ?in", q.label, re.I)
        ]
        planned = self.decide(questions)
        form.fill(page, planned, None)
        if any(p.missing and p.question.required for p in planned):
            raise NeedsHuman(
                "sign_in",
                "The employer's account page asks for something JobApplier can't fill. "
                "Create the account on the site with the shared password from Accounts.",
                page.screenshot(full_page=True),
            )

    def _register(self, page: Page, login: Login) -> None:
        _fill_all(page, _LOGIN_FIELDS, login.username)
        _fill_all(page, "input[type=password]", login.password)
        self._fill_extra(page)
        if not _click_text(
            page, _CLICKABLE, r"^\s*(create( an| my)? account|sign ?up|register|continue|submit)"
        ):
            raise EngineError("Couldn't find the employer's create-account button.")
        _settle(page)

    def _sign_in(self, page: Page, login: Login) -> None:
        _fill_all(page, _LOGIN_FIELDS, login.username)
        if not _visible(page, "input[type=password]"):
            _click_text(page, _CLICKABLE, r"^\s*(next|continue)\b")
            _settle(page)
        _fill_all(page, "input[type=password]", login.password)
        if not _click_text(
            page, _CLICKABLE, r"^\s*(sign ?in|log ?in|continue|submit|next|create( an)? account)\b"
        ):
            raise EngineError("Couldn't find the employer's sign-in button.")
        _settle(page)

    def next_page(self, page):
        clickable = page.locator(_CLICKABLE).filter(visible=True)
        if clickable.filter(has_text=re.compile(self.submit_text, re.I)).count():
            return False  # the last page: only the real Submit is left
        button = clickable.filter(has_text=re.compile(self._NEXT, re.I))
        if not button.count():
            return False
        before = page.locator("body").inner_text()
        button.first.click()
        _settle(page)
        if page.locator("body").inner_text() == before:
            errors = _page_errors(page)
            detail = f" The page said: {' / '.join(errors)}" if errors else ""
            raise EngineError(f"The employer's form didn't move to its next page.{detail}"[:300])
        return True


class _StopForPreview(Exception):
    pass


ADAPTERS: dict[str, type[Adapter]] = {
    "greenhouse": Greenhouse,
    "lever": Lever,
    "ashby": Ashby,
    "workday": Workday,
    "site": Site,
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
    transcript: FilePayload | None = None,
    pressing: Callable[[], None] | None = None,
) -> FormRun:
    """Open the form, fill what the plan allows and, when ``submit`` is set and nothing
    required is missing, submit it and wait for the confirmation. ``pressing`` runs just
    before Submit is pressed: it records that point durably, and raising stops the run."""
    adapter = ADAPTERS[target.kind]()
    plan = decide

    def decide(questions: list[Question]) -> list[Planned]:
        return plan([q for q in questions if not _TRAP.search(f"{q.label} {q.name}")])

    adapter.decide, adapter.live = decide, live
    adapter.scope = scope = _Scope(target)
    account = _accounts(account)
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
                context.route("**/*", _router(target, live, html, submit=submit, scope=scope))
                page = context.new_page()
                page.set_default_timeout(timeout_ms or (20_000 if live else 4_000))
                return _drive(
                    page,
                    adapter,
                    target,
                    decide,
                    resume,
                    submit,
                    account,
                    live,
                    confirm_plan,
                    transcript,
                    pressing,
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


def _drive(
    page,
    adapter,
    target,
    decide,
    resume,
    submit,
    account,
    live,
    confirm_plan,
    transcript=None,
    pressing=None,
) -> FormRun:
    try:
        page = adapter.open(page, target, submit=submit, account=account) or page
    except _StopForPreview:
        return FormRun([], page.screenshot(full_page=True), note="sign_in_first")
    _check_blockers(page)
    if live and target.kind != "site" and detect(page.url) != target:
        raise NeedsHuman(
            "target_changed", "The employer redirected to a different page. Review it manually."
        )

    planned: list[Planned] = []
    for _ in range(_MAX_PAGES):
        questions = form.read_questions(page)
        if live and not questions:
            raise EngineError("The employer application form could not be found. Open it manually.")
        page_plan = decide(questions)
        for entry in form.fill(page, page_plan, resume, transcript):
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
    if live and target.kind != "site" and detect(page.url) != target:
        raise NeedsHuman(
            "target_changed", "The employer redirected to a different page. Review it manually."
        )
    if not submit:
        return FormRun(planned, shot)

    if confirm_plan is not None and not confirm_plan(planned):
        return FormRun(planned, shot, note="preview_changed")

    before = page.locator("body").inner_text()
    if pressing is not None:
        pressing()
    adapter.submit(page)
    confirmation = _wait_for_text(page, _SUCCESS, 30_000 if live else 3_000, before)
    if confirmation is None:
        _check_blockers(page)
        errors = _page_errors(page)
        detail = f" The page said: {' / '.join(errors)}" if errors else ""
        if live:
            # Submit was pressed: it may have gone through. Never retry blindly.
            raise NeedsHuman(
                "unconfirmed",
                "JobApplier pressed Submit, but the employer didn't show a confirmation. Check "
                f"your email or the employer's site before applying again.{detail}"[:300],
                page.screenshot(full_page=True),
            )
        raise EngineError(f"The form didn't confirm the submission.{detail}"[:300])
    return FormRun(planned, page.screenshot(full_page=True), True, confirmation)
