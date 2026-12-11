"""Trusted local form used by the application's dry-run preview."""

from html import escape

PREVIEW_HTML = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>Application dry run</title>
<style>
  body { font: 16px system-ui; margin: 36px auto; max-width: 600px; color: #172033; }
  fieldset { border: 1px solid #cbd5e1; border-radius: 10px; margin: 16px 0; padding: 16px; }
  label { display: block; margin: 8px 0; }
  textarea, input:not([type=file]) { display: block; width: 95%; padding: 6px; }
  button { padding: 6px 12px; }
</style>
<h1>Application dry run</h1>
<form method="post">
  <fieldset data-step="contact">
    <legend>Contact information</legend>
    <label>Full name <input name="full_name" required></label>
    <label>Email <input name="email" type="email" required></label>
    <label>Phone <input name="phone" type="tel"></label>
    <label>Location <input name="location"></label>
    <button type="button" data-next>Continue</button>
  </fieldset>
  <fieldset data-step="documents" hidden>
    <legend>Links and résumé</legend>
    <label>LinkedIn <input name="linkedin_url" type="url"></label>
    <label>GitHub <input name="github_url" type="url"></label>
    <label>Website <input name="website_url" type="url"></label>
    <label>Résumé <input name="resume" type="file" accept=".pdf,.docx" required></label>
    <button type="button" data-next>Continue</button>
  </fieldset>
  <fieldset data-step="review" hidden>
    <legend>Review</legend>
    <p>Dry-run preview. Your application stays in JobApplier.</p>
    <button type="submit" disabled>Submit application</button>
  </fieldset>
</form>
<script>
  const steps = Array.from(document.querySelectorAll("[data-step]"));
  steps.forEach((step, index) => {
    const next = step.querySelector("[data-next]");
    next?.addEventListener("click", () => {
      step.hidden = true;
      steps[index + 1].hidden = false;
      if (index + 1 === steps.length - 1) {
        steps.forEach((section) => { section.hidden = false; });
        document.querySelectorAll("[data-next]").forEach((button) => { button.hidden = true; });
      }
    });
  });
</script>
</html>"""


def preview_with_questions(questions: list[tuple[str, str]]) -> str:
    if not questions:
        return PREVIEW_HTML
    fields = "\n".join(
        f'<label>{escape(question)} <textarea name="{escape(name)}" rows="4" required>'
        f"</textarea></label>"
        for name, question in questions
    )
    section = f"""
    <fieldset data-step="questions" hidden>
      <legend>Application questions</legend>
      {fields}
      <button type="button" data-next>Continue</button>
    </fieldset>
    """
    return PREVIEW_HTML.replace(
        '  <fieldset data-step="review"', section + '  <fieldset data-step="review"'
    )


_REVIEW_DRY = """    <p>Dry-run preview. Your application stays in JobApplier.</p>
    <button type="submit" disabled>Submit application</button>"""


def practice_submission(html: str, confirmation: str) -> str:
    """The same form with an enabled submit button that the practice portal acknowledges
    on the page. Submitting never leaves the browser: CSP blocks form actions and the
    handler prevents the default navigation."""
    if _REVIEW_DRY not in html or not confirmation.replace("-", "").isalnum():
        raise ValueError("Unexpected practice form.")
    review = f"""    <p>Practice portal: submitting here sends nothing to an employer.</p>
    <button type="submit" data-practice-submit>Submit application</button>
    <p id="confirmation" hidden>Application received.
      Confirmation <span data-confirmation>{escape(confirmation)}</span></p>"""
    script = """<script>
  document.querySelector("form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!event.target.checkValidity()) return;
    document.querySelector("[data-practice-submit]").disabled = true;
    document.getElementById("confirmation").hidden = false;
  });
</script>
</html>"""
    return html.replace(_REVIEW_DRY, review).replace("</html>", "", 1).rstrip() + "\n" + script
