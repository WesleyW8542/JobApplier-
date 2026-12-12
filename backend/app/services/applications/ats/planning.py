"""Decide what goes into each question of an employer's form. Pure functions, no browser.

Every value comes from something the user confirmed: profile fields, education and work
entries, approved answers for this application, or saved reusable answers. Rules that never
bend:

* Demographic questions (gender, race, veteran, disability...) get the form's own "decline"
  option, or stay blank. They are never inferred or answered from the profile.
* Work authorization and sponsorship come only from the explicit profile answers.
* Anything else that is required and has no confirmed answer becomes a question for the
  user (``source="missing"``). Nothing is made up.
* Form labels are untrusted page text. They're matched with fixed patterns here and are
  never treated as instructions.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

# Kinds the page reader reports.
TEXT_KINDS = {"text", "email", "tel", "url", "number", "date", "textarea", "search"}
CHOICE_KINDS = {"select", "combobox", "radio", "buttons", "listbox"}
MULTI_KINDS = {"checkboxes"}

_MAX_LABEL = 300


@dataclass
class Question:
    ref: str  # handle the page reader put on the control (data-ja-ref)
    label: str
    kind: str  # one of TEXT_KINDS, CHOICE_KINDS, MULTI_KINDS, "checkbox" or "file"
    required: bool
    options: list[str] = field(default_factory=list)
    name: str = ""  # the control's name/id: a hint for well-known system fields

    @property
    def key(self) -> str:
        return normalize(self.label)


@dataclass
class Planned:
    question: Question
    value: str | list[str] | None  # None: leave as is
    source: str  # profile | education | experience | answer | salary | decline | consent | file
    #              | missing | skip
    shown: str = ""  # what the review screen shows (never file contents)
    # For missing entries: "profile" when a profile field or document would answer it,
    # "question" when the user has to answer the question itself.
    fix: str = ""

    @property
    def missing(self) -> bool:
        return self.source == "missing"


@dataclass
class Facts:
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    website_url: str | None = None
    work_authorization: str | None = None
    requires_sponsorship: bool | None = None
    availability: str | None = None
    school: str | None = None
    degree: str | None = None
    field_of_study: str | None = None
    graduation: str | None = None  # YYYY-MM
    gpa: str | None = None
    current_company: str | None = None
    current_title: str | None = None
    country: str | None = None
    resume_name: str | None = None
    transcript_name: str | None = None  # the default transcript, attached only when asked
    # Exact-question answers: approved for this application, then the reusable library.
    answers: dict[str, str] = field(default_factory=dict)
    salary: Callable[[], str | None] = lambda: None


def normalize(text: str) -> str:
    text = text.split("\nOptions:", 1)[0]
    text = re.sub(r"[*✱]|\(required\)", " ", text, flags=re.IGNORECASE)
    return " ".join(text.casefold().split())[:_MAX_LABEL]


def clean_label(text: str) -> str:
    text = re.sub(r"[✱]|\(required\)", " ", text, flags=re.IGNORECASE)
    text = " ".join(text.split()).strip(" *:")
    return text[:_MAX_LABEL]


def _is_question(label: str) -> bool:
    """Profile-field rules only apply to short field names, never to full questions:
    "Degree" is a field, "Are you enrolled in a degree program?" is a question."""
    return "?" in label or len(label.split()) > 8


def _first_last(full: str | None) -> tuple[str | None, str | None]:
    parts = (full or "").split()
    if len(parts) < 2:
        return (parts[0] if parts else None), None
    return parts[0], " ".join(parts[1:])


_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]  # fmt: skip


def _graduation_text(value: str | None) -> str | None:
    if not value or not re.fullmatch(r"\d{4}-\d{2}", value):
        return value
    year, month = value.split("-")
    return f"{_MONTHS[int(month) - 1]} {year}"


# ---- choosing among options --------------------------------------------------------------

_DECLINE = re.compile(
    r"decline|prefer not|not (?:wish|want) to|don.?t wish|do not wish|choose not|"
    r"rather not|not to (?:answer|disclose|self.identify)|i do not want",
    re.IGNORECASE,
)
_YES = re.compile(r"^(?:yes|y|true)\b", re.IGNORECASE)
_NO = re.compile(r"^(?:no|n|false)\b", re.IGNORECASE)


def pick(options: list[str], wanted: str) -> str | None:
    """The option that means ``wanted``: exact, then yes/no, then a unique prefix match."""
    if not options:
        return None
    norm = {o: " ".join(o.casefold().split()) for o in options}
    target = " ".join(wanted.casefold().split())
    for option, text in norm.items():
        if text == target:
            return option
    for pattern in (_YES, _NO):
        if pattern.match(target):
            hits = [o for o, t in norm.items() if pattern.match(t)]
            return hits[0] if len(hits) == 1 else None
    hits = [o for o, t in norm.items() if t.startswith(target) or target.startswith(t)]
    return hits[0] if len(hits) == 1 else None


def decline_option(options: list[str]) -> str | None:
    hits = [o for o in options if _DECLINE.search(o)]
    return hits[0] if hits else None


# ---- the rules -----------------------------------------------------------------------------

_DEMOGRAPHIC = re.compile(
    r"\b(?:gender|sex|race|racial|ethnic(?:ity)?|hispanic|latin[oax]|veteran|disabilit(?:y|ies)|"
    r"sexual orientation|transgender|pronouns?|lgbt\w*)\b",
    re.IGNORECASE,
)
_AUTHORIZED = re.compile(
    r"(?:legally )?(?:authori[sz]ed|eligible|able|permitted) to (?:work|be employed)|"
    r"right to work|work authori[sz]ation|work permit",
    re.IGNORECASE,
)
_SPONSORSHIP = re.compile(r"sponsor", re.IGNORECASE)
_HEARD = re.compile(
    r"how did you (?:hear|find|learn)|where did you (?:hear|find|see)|"
    r"source of (?:your )?application",
    re.IGNORECASE,
)
_CONSENT = re.compile(
    r"\b(?:acknowledge|agree|consent|certify|attest|confirm that|accept|i have read|"
    r"privacy (?:policy|notice)|terms)\b",
    re.IGNORECASE,
)
_MESSAGING = re.compile(r"text message|sms|marketing|newsletter|talent (?:community|network)", re.I)
_SALARY = re.compile(
    r"(?:salary|compensation|pay|wage|hourly rate)\b.*\b(?:expect|desire|requirement|looking)|"
    r"(?:expected|desired) (?:salary|compensation|pay|hourly rate)",
    re.IGNORECASE,
)
_ONLINE = re.compile(r"job board|online|internet|website|web search|linkedin|other", re.I)


def _field_rule(q: Question, f: Facts) -> tuple[str | None, str] | None:
    """(value, source) for a profile-style field, or None when the label isn't one."""
    label = q.key
    name = q.name.casefold()
    first, last = _first_last(f.full_name)
    if _is_question(label):
        return None
    rules: list[tuple[str, Callable[[], tuple[str | None, str]]]] = [
        (r"preferred (?:first )?name|nickname", lambda: (None, "skip")),
        (r"first name|given name|^first$", lambda: (first, "profile")),
        (r"last name|family name|surname|^last$", lambda: (last, "profile")),
        (r"^(?:full |legal |your )?name\b|full name", lambda: (f.full_name, "profile")),
        (r"e-?mail", lambda: (f.email, "profile")),
        (r"phone device|device type", lambda: ("Mobile", "profile")),
        (r"phone|mobile|cell", lambda: (f.phone, "profile")),
        (r"linkedin", lambda: (f.linkedin_url, "profile")),
        (r"github", lambda: (f.github_url, "profile")),
        (
            r"portfolio|personal (?:site|website)|^website|other website|blog",
            lambda: (f.website_url, "profile"),
        ),  # fmt: skip
        (r"^country", lambda: (f.country, "profile")),
        # A street address or postal code isn't in the profile: the user is asked.
        (r"address line|street|postal|zip", lambda: (None, "profile")),
        (r"city", lambda: (_part(f.location, 0), "profile")),
        (r"^state\b|state/province|^province|^region", lambda: (_part(f.location, 1), "profile")),
        (r"location|where are you (?:based|located)|address", lambda: (f.location, "profile")),
        (r"school|university|college|institution", lambda: (f.school, "education")),
        (r"discipline|major|field of study|area of study", lambda: (f.field_of_study, "education")),
        (r"graduat", lambda: (_graduation_text(f.graduation), "education")),
        (r"\bgpa\b|grade point", lambda: (f.gpa, "education")),
        (r"degree", lambda: (f.degree, "education")),
        (
            r"current (?:company|employer)|^company$|^organi[sz]ation$|^org$",
            lambda: (f.current_company, "experience"),
        ),  # fmt: skip
        (r"current (?:job )?title|^title$", lambda: (f.current_title, "experience")),
        (r"start date|availab|when can you start", lambda: (f.availability, "profile")),
    ]
    if name == "org":
        return f.current_company, "experience"
    for pattern, value in rules:
        if re.search(pattern, label):
            return value()
    return None


def _part(location: str | None, index: int) -> str | None:
    parts = [p.strip() for p in (location or "").split(",")]
    return parts[index] or None if len(parts) > index else None


def _yes_no(flag: bool | None) -> str | None:
    return None if flag is None else ("Yes" if flag else "No")


def _authorized(f: Facts) -> str | None:
    return {"citizen_or_permanent_resident": "Yes", "not_authorized": "No"}.get(
        f.work_authorization or ""
    )


_PROFILE_SOURCES = {"profile", "education", "experience", "file"}


def _choose(q: Question, wanted: str | None, source: str) -> Planned:
    fix = "profile" if source in _PROFILE_SOURCES else "question"
    if wanted is None:
        return _missing_or_skip(q, fix)
    if q.kind in CHOICE_KINDS and q.options:
        option = pick(q.options, wanted)
        # A confirmed value that fits none of the choices needs the user's eye.
        return Planned(q, option, source, option) if option else _missing_or_skip(q)
    if q.kind in MULTI_KINDS:
        option = pick(q.options, wanted)
        return Planned(q, [option], source, option) if option else _missing_or_skip(q)
    if q.kind == "checkbox":
        return _missing_or_skip(q)
    return Planned(q, wanted, source, wanted)


def _missing_or_skip(q: Question, fix: str = "question") -> Planned:
    if q.required:
        return Planned(q, None, "missing", fix=fix)
    return Planned(q, None, "skip")


def plan_one(q: Question, f: Facts) -> Planned:
    label = q.key
    text_options = " ".join(q.options)

    if q.kind == "file":
        # "Unofficial transcript", "Academic transcript (PDF)": the user's own uploaded file.
        if re.search(r"transcript|academic record|grade report", label + " " + q.name.casefold()):
            if f.transcript_name:
                return Planned(q, "transcript", "file", f.transcript_name)
            return _missing_or_skip(q, "upload")
        if re.search(r"resume|cv\b|curriculum", label + " " + q.name.casefold()):
            if f.resume_name:
                return Planned(q, "resume", "file", f.resume_name)
            return _missing_or_skip(q, "profile")
        return _missing_or_skip(q, "upload")  # cover letters and other uploads: never generated

    if _DEMOGRAPHIC.search(label) and not _AUTHORIZED.search(label):
        option = decline_option(q.options)
        if option and q.kind in CHOICE_KINDS:
            return Planned(q, option, "decline", option)
        if option and q.kind in MULTI_KINDS:
            return Planned(q, [option], "decline", option)
        return _missing_or_skip(q) if q.required else Planned(q, None, "skip")

    if q.kind in {"checkbox", *MULTI_KINDS} and (
        _CONSENT.search(label) or _CONSENT.search(text_options)
    ):
        if not q.required or _MESSAGING.search(label + " " + text_options):
            return Planned(q, None, "skip")
        value = q.options if q.kind in MULTI_KINDS else "checked"
        return Planned(q, value, "consent", "Acknowledged")

    if _MESSAGING.search(label) and q.kind in CHOICE_KINDS:
        if not q.required:
            return Planned(q, None, "skip")
        option = pick(q.options, "No") or decline_option(q.options)
        return Planned(q, option, "consent", option) if option else _missing_or_skip(q)

    # An answer the user approved for exactly this question wins over every rule below.
    if q.key in f.answers:
        return _choose(q, f.answers[q.key], "answer")

    if _SPONSORSHIP.search(label):
        return _choose(q, _yes_no(f.requires_sponsorship), "profile")
    if _AUTHORIZED.search(label):
        if f.work_authorization == "visa_holder":
            return _missing_or_skip(q)  # depends on the visa and the job: the user answers
        return _choose(q, _authorized(f), "profile")
    if _SALARY.search(label):
        return _choose(q, f.salary(), "salary")
    if _HEARD.search(label):
        if q.options:
            hits = [o for o in q.options if _ONLINE.search(o)]
            return Planned(q, hits[0], "profile", hits[0]) if hits else _missing_or_skip(q)
        return Planned(q, "Online job board", "profile", "Online job board")

    rule = _field_rule(q, f)
    if rule is not None:
        value, source = rule
        if source == "skip":
            return Planned(q, None, "skip")
        return _choose(q, value, source)
    return _missing_or_skip(q)


def plan(questions: list[Question], facts: Facts) -> list[Planned]:
    return [plan_one(q, facts) for q in questions]


def question_text(q: Question) -> str:
    """How a missing question is shown to the user: the label, plus the choices if any."""
    text = clean_label(q.label) or "Unlabelled question"
    if q.options and q.kind in CHOICE_KINDS | MULTI_KINDS:
        text += "\nOptions: " + " · ".join(o[:80] for o in q.options[:12])
    return text[:2000]
