"""Read the questions on an application page and fill them, for any of the supported systems.

The reader tags each control with ``data-ja-ref`` so the filler can find it again. Password
fields are never read or reported: sign-in is handled separately (see ``engine``).
"""

from playwright.sync_api import FilePayload, Page

from app.services.applications.ats.planning import Planned, Question, pick

# Returns [{ref, label, kind, required, options, name}] in page order.
COLLECT = r"""() => {
  let next = Number(document.body.dataset.jaNext || 0);
  const tag = (el, suffix) => {
    if (!el.dataset.jaRef) el.dataset.jaRef = suffix === undefined ? String(next++) : suffix;
    return el.dataset.jaRef;
  };
  const words = (el) => (el ? (el.innerText || el.textContent || '') : '')
    .replace(/\s+/g, ' ').trim();
  const shown = (el) => {
    if (!el || !el.isConnected || el.closest('[hidden]')) return false;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
    const box = el.getBoundingClientRect();
    return box.width > 0 || box.height > 0;
  };
  const CONTROLS = 'input, textarea, select, [role=combobox], button[aria-haspopup=listbox]';
  const LABELISH = 'legend, label, [class*="label" i], [class*="question-title" i], ' +
    '[id$="-label"], [data-automation-id*="label" i]';
  const own = (el) => {
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const text = by.split(/\s+/).map((id) => words(document.getElementById(id))).join(' ');
      const first = document.getElementById(by.split(/\s+/)[0]);
      if (text.trim()) return { text: text.trim(), el: first };
    }
    if (el.labels && el.labels.length && words(el.labels[0])) {
      return { text: words(el.labels[0]), el: el.labels[0] };
    }
    const aria = el.getAttribute('aria-label');
    return aria && aria.trim() ? { text: aria.trim(), el: null } : null;
  };
  // The nearest label-like element before ``el`` that holds no controls of its own.
  const container = (el, skip) => {
    let node = el.parentElement;
    for (let depth = 0; node && depth < 7; depth++, node = node.parentElement) {
      const found = [...node.querySelectorAll(LABELISH)].filter((c) =>
        !skip.has(c) && !c.querySelector(CONTROLS) && words(c) &&
        (c.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING));
      if (found.length) {
        const c = found[found.length - 1];
        return { text: words(c), el: c };
      }
    }
    return null;
  };
  const required = (els, label) => els.some((el) => el.required ||
      el.getAttribute('aria-required') === 'true') ||
    (label && (/[*✱]/.test(label.text) ||
      (label.el && (/required/i.test(label.el.className) ||
        label.el.querySelector('abbr[title*="required" i], .required')))));

  const out = [];
  const grouped = new Set();
  for (const box of document.querySelectorAll('[class*="yesno" i]')) {
    const buttons = [...box.querySelectorAll('button')].filter(shown);
    if (buttons.length < 2 || box.closest('[hidden]')) continue;
    const ref = tag(box);
    buttons.forEach((b, i) => tag(b, `${ref}.${i}`));
    box.querySelectorAll('input').forEach((i) => grouped.add(i));
    const label = container(box, new Set());
    out.push({ ref, label: label ? label.text : '', kind: 'buttons',
      required: !!required([], label), options: buttons.map(words), name: '' });
  }
  for (const el of document.querySelectorAll(CONTROLS)) {
    if (grouped.has(el) || el.disabled || el.closest('[hidden], [data-ja-skip]')) continue;
    if (el.closest('[role=listbox], .iti__dropdown-content')) continue;
    const name = el.getAttribute('name') || el.id || '';
    const type = (el.getAttribute('type') || '').toLowerCase();
    const tagName = el.tagName.toLowerCase();
    if (tagName === 'input' &&
      ['hidden', 'submit', 'button', 'image', 'reset', 'password'].includes(type)) continue;
    if (tagName === 'input' && !type && !el.id && !el.name && !el.getAttribute('aria-label')) {
      continue; // a required-value shim next to a custom dropdown
    }
    if (!['input', 'textarea', 'select', 'button'].includes(tagName)) continue; // select2 spans

    if (type === 'file') {
      if (!shown(el) && !shown(el.parentElement)) continue;
      const label = own(el) || container(el, new Set());
      out.push({ ref: tag(el), label: label ? label.text : name, kind: 'file',
        required: !!required([el], label), options: [], name });
      continue;
    }
    if (type === 'radio' || type === 'checkbox') {
      const group = el.name
        ? [...document.querySelectorAll(`input[type="${type}"][name="${CSS.escape(el.name)}"]`)]
        : [el];
      const visible = group.filter((i) => !i.closest('[hidden]') &&
        (shown(i) || (i.labels && i.labels[0] && shown(i.labels[0]))));
      group.forEach((i) => grouped.add(i));
      if (!visible.length) continue;
      const optionLabels = new Set(visible.flatMap((i) => [...(i.labels || [])]));
      const optionText = (i) => (i.labels && i.labels[0] ? words(i.labels[0]) : '') ||
        i.getAttribute('aria-label') || i.value;
      const asked = container(visible[0], optionLabels);
      if (type === 'checkbox' && visible.length === 1) {
        const mine = own(el);
        // "I have read and consent to the terms" is its own question; "I acknowledge" or
        // "Yes" needs the question above it.
        const label = mine && mine.text.split(' ').length > 3 ? mine : (asked || mine);
        out.push({ ref: tag(el), label: label ? label.text : name, kind: 'checkbox',
          required: !!required(visible, label), options: [mine ? mine.text : optionText(el)],
          name });
        continue;
      }
      const ref = String(next++);
      visible.forEach((i, n) => { i.dataset.jaRef = `${ref}.${n}`; });
      out.push({ ref, label: asked ? asked.text : name,
        kind: type === 'radio' ? 'radio' : 'checkboxes',
        required: !!required(visible, asked), options: visible.map(optionText), name });
      continue;
    }
    const isSelect2 = tagName === 'select' && /select2-hidden-accessible/.test(el.className);
    if (!shown(el) && !isSelect2) continue;
    const label = own(el) || container(el, new Set());
    let kind = tagName === 'textarea' ? 'textarea' : tagName === 'select' ? 'select'
      : tagName === 'button' ? 'listbox'
      : el.getAttribute('role') === 'combobox' ? 'combobox'
      : ['email', 'tel', 'url', 'number', 'date', 'search'].includes(type) ? type : 'text';
    const options = kind === 'select'
      ? [...el.options].filter((o) => o.value !== '' && words(o)).map(words) : [];
    out.push({ ref: tag(el), label: label ? label.text : (el.placeholder || name), kind,
      required: !!required([el], label), options, name });
  }
  document.body.dataset.jaNext = String(next);
  const at = (item) => document.querySelector(
    `[data-ja-ref="${item.ref}"], [data-ja-ref="${item.ref}.0"]`);
  const after = Node.DOCUMENT_POSITION_FOLLOWING;
  out.sort((a, b) => (at(a).compareDocumentPosition(at(b)) & after ? -1 : 1));
  return out;
}"""

_OPTION = '[role="option"]:visible'
_MAX_OPTIONS = 60


def read_questions(page: Page) -> list[Question]:
    raw = page.evaluate(COLLECT)
    questions = [
        Question(
            ref=str(item["ref"]),
            label=str(item["label"])[:500],
            kind=str(item["kind"]),
            required=bool(item["required"]),
            options=[str(o)[:200] for o in item["options"]][:_MAX_OPTIONS],
            name=str(item["name"])[:200],
        )
        for item in raw
    ]
    for question in questions:
        if question.kind in {"combobox", "listbox"}:
            question.options = _peek_options(page, question)
    return questions


def _control(page: Page, ref: str):
    return page.locator(f'[data-ja-ref="{ref}"]')


def _peek_options(page: Page, question: Question) -> list[str]:
    """Open a custom dropdown to read its choices, then close it. Search-style lists (empty
    until you type, or very long like countries) return no options."""
    control = _control(page, question.ref)
    try:
        control.click()
        page.wait_for_timeout(150)
        options = [" ".join(t.split()) for t in page.locator(_OPTION).all_inner_texts()]
    finally:
        page.keyboard.press("Escape")
    options = [o for o in options if o]
    return options if 0 < len(options) <= _MAX_OPTIONS else []


def _choose_open_option(page: Page, wanted: str) -> bool:
    options = page.locator(_OPTION)
    texts = [" ".join(t.split()) for t in options.all_inner_texts()]
    choice = pick(texts, wanted)
    if choice is None:
        lowered = wanted.casefold()
        matches = [t for t in texts if lowered in t.casefold()]
        choice = matches[0] if matches else None
    if choice is None:
        return False
    options.nth(texts.index(choice)).click()
    return True


def fill(
    page: Page,
    planned: list[Planned],
    resume: FilePayload | None,
    transcript: FilePayload | None = None,
) -> list[Planned]:
    """Fill every planned value. Returns the entries that could not be filled. A file
    question's value names which upload goes in: "resume" or "transcript"."""
    failed = []
    for entry in planned:
        q, value = entry.question, entry.value
        if value is None:
            continue
        control = _control(page, q.ref)
        try:
            if q.kind == "file":
                upload = transcript if value == "transcript" else resume
                if upload is None:
                    raise ValueError
                control.set_input_files(upload)
            elif q.kind in {"radio", "checkboxes", "buttons"}:
                for item in value if isinstance(value, list) else [value]:
                    target = _control(page, f"{q.ref}.{q.options.index(item)}")
                    if q.kind == "buttons":
                        target.click()
                    else:
                        target.check(force=True)
            elif q.kind == "checkbox":
                control.check(force=True)
            elif q.kind == "select":
                control.select_option(label=str(value), force=True)
            elif q.kind == "combobox":
                control.click()
                control.fill(str(value))
                page.wait_for_timeout(250)
                if not _choose_open_option(page, str(value)):
                    page.keyboard.press("Escape")
                    raise ValueError
            elif q.kind == "listbox":
                control.click()
                page.wait_for_timeout(150)
                if not _choose_open_option(page, str(value)):
                    page.keyboard.press("Escape")
                    raise ValueError
            else:
                control.fill(str(value))
        except Exception:  # any control that can't be filled is reported, not fatal
            failed.append(entry)
    return failed
