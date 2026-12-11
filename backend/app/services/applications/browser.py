"""Run trusted dry-run forms without sending any page requests over the network."""

from dataclasses import dataclass

from playwright.sync_api import Error, FilePayload, Locator, Page, Route, sync_playwright

from app.services.applications.preview import PREVIEW_HTML, practice_submission

_PREVIEW_URL = "https://application-preview.invalid/"
_FIELD_ALIASES = {
    "full_name": "full_name",
    "name": "full_name",
    "first_name": "first_name",
    "last_name": "last_name",
    "email": "email",
    "phone": "phone",
    "location": "location",
    "linkedin_url": "linkedin_url",
    "github_url": "github_url",
    "website_url": "website_url",
}
_FIELD_LABELS = {
    "full_name": "Full name",
    "first_name": "First name",
    "last_name": "Last name",
    "email": "Email",
    "phone": "Phone",
    "location": "Location",
    "linkedin_url": "LinkedIn",
    "github_url": "GitHub",
    "website_url": "Website",
}


class PreviewError(Exception):
    """A dry run could not reach the review step."""


@dataclass(frozen=True)
class PreviewResult:
    screenshot: bytes
    missing_fields: list[str]
    resume_attached: bool


def _advance(page: Page, fields: dict[str, str], resume: FilePayload | None) -> PreviewResult:
    missing: list[str] = []
    attached = False
    steps = page.locator("form [data-step]:visible")
    review: Locator = steps.and_(page.locator('[data-step="review"]'))
    step = steps.first
    for _ in range(8):
        if review.is_visible():
            return PreviewResult(
                page.screenshot(full_page=True), list(dict.fromkeys(missing)), attached
            )

        current = step.get_attribute("data-step")

        for control in step.locator("input:visible, textarea:visible, select:visible").all():
            name = control.get_attribute("name") or ""
            kind = control.get_attribute("type")
            required = control.get_attribute("required") is not None
            key = name if name.startswith("answer_") else _FIELD_ALIASES.get(name)
            if kind == "file" and name == "resume":
                if resume is not None:
                    control.set_input_files(resume)
                    attached = True
                elif required:
                    missing.append("Résumé")
            elif kind == "file" and required:
                missing.append("Additional required upload")
            elif (
                key
                and kind in {None, "text", "email", "tel", "url"}
                and fields.get(key)
                and control.evaluate("(el) => el.matches('input, textarea') && !el.readOnly")
                and control.is_enabled()
            ):
                control.fill(fields[key])
            if kind != "file" and required and not control.evaluate("(el) => el.validity.valid"):
                missing.append(_FIELD_LABELS.get(key or "", "Additional required question"))

        next_button = step.locator("button[type=button][data-next]:visible")
        if next_button.count() != 1:
            break
        next_button.click()
        page.wait_for_function(
            """current => {
                const visible = [...document.querySelectorAll('form [data-step]')]
                    .filter(step => step.getClientRects().length);
                return visible.some(step => step.dataset.step === 'review')
                    || (visible.length === 1 && visible[0].dataset.step !== current);
            }""",
            arg=current,
            timeout=2_000,
        )
    raise PreviewError("The local form did not reach its review step.")


def run_preview(
    fields: dict[str, str], resume: FilePayload | None, *, html: str = PREVIEW_HTML
) -> PreviewResult:
    return _run(html, lambda page: _advance(page, fields, resume))


def run_submission(
    fields: dict[str, str],
    resume: FilePayload | None,
    *,
    confirmation: str,
    html: str = PREVIEW_HTML,
) -> PreviewResult:
    """Fill the practice form, then press its submit button and wait for the portal's
    acknowledgement. Refuses to submit when anything required is missing."""

    def submit(page: Page) -> PreviewResult:
        filled = _advance(page, fields, resume)
        if filled.missing_fields:
            raise PreviewError("Required fields are missing, so nothing was submitted.")
        page.locator('[data-step="review"] button[type=submit][data-practice-submit]').click()
        shown = page.locator("[data-confirmation]")
        shown.wait_for(state="visible", timeout=2_000)
        if shown.inner_text().strip() != confirmation:
            raise PreviewError("The practice portal did not confirm the submission.")
        return PreviewResult(page.screenshot(full_page=True), [], filled.resume_attached)

    return _run(practice_submission(html, confirmation), submit)


def _run(html: str, action) -> PreviewResult:
    def route_request(route: Route) -> None:
        request = route.request
        if (
            request.url == _PREVIEW_URL
            and request.method == "GET"
            and request.is_navigation_request()
        ):
            route.fulfill(
                content_type="text/html; charset=utf-8",
                body=html,
                headers={
                    "Content-Security-Policy": (
                        "default-src 'none'; script-src 'unsafe-inline'; "
                        "style-src 'unsafe-inline'; "
                        "form-action 'none'; base-uri 'none'"
                    )
                },
            )
        else:
            route.abort()

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(timeout=10_000)
            try:
                context = browser.new_context(service_workers="block", accept_downloads=False)
                context.route("**/*", route_request)
                page = context.new_page()
                page.set_default_timeout(2_000)
                page.goto(_PREVIEW_URL)
                return action(page)
            finally:
                browser.close()
    except Error as exc:
        raise PreviewError(
            "The browser preview failed. Check that Playwright Chromium is installed, then retry."
        ) from exc
