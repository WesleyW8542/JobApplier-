"""Posted-pay parsing, the minimum-pay check, and tailored salary-expectation answers."""

import pytest
from sqlalchemy import update

from app.models.jobs import Job
from app.services.clarifications import salary
from app.services.matching.pay import parse_pay
from app.services.profile.schemas import ProfileOut
from tests.test_clarifications import action, ask, prepare
from tests.test_jobs_api import H
from tests.test_matching_units import cand, job, status_of


@pytest.mark.parametrize(
    ("salary_text", "description", "expected"),
    [
        ("USD 30 to 45 per hour wage", None, (30, 45, "hour")),  # Lever salaryRange
        ("$150K - $180K", None, (150_000, 180_000, "year")),  # Ashby summary, no period
        ("$45/hr", None, (45, 45, "hour")),
        ("$22.50 hourly", None, (22.5, 22.5, "hour")),
        ("$7,000 - $9,500 a month", None, (7000, 9500, "month")),
        (None, "We raised $10M. Pay for this internship is $35 - $42 per hour.", (35, 42, "hour")),
        # A salary for full-time staff plus the intern rate: the hourly rate wins.
        (
            None,
            "Base salary $120,000 - $150,000 annually. Interns earn $40/hour.",
            (40, 40, "hour"),
        ),
    ],
)
def test_parse_pay_formats(salary_text, description, expected):
    pay = parse_pay(salary_text, description)
    assert (pay.low, pay.high, pay.period) == expected


@pytest.mark.parametrize(
    ("salary_text", "description"),
    [
        ("€50,000 - €60,000", None),  # other currencies are ignored, never converted
        ("Competitive", None),
        (None, "We have 500 employees, $3B revenue and 40 offices."),
        (None, "Python 3, 40 hours a week."),  # no currency: not pay
    ],
)
def test_parse_pay_ignores_non_pay(salary_text, description):
    assert parse_pay(salary_text, description) is None


def test_minimum_pay_check():
    c = cand(min_hourly_pay=30)
    assert status_of(job(salary_text="$20 - $25 per hour"), c) == ("ineligible", {"pay": "fail"})
    assert status_of(job(salary_text="$25 - $35 per hour"), c)[1] == {"pay": "pass"}
    assert status_of(job(salary_text="$100K - $120K"), c)[1] == {"pay": "pass"}
    # Unposted pay never blocks a job, and no minimum means no check.
    assert status_of(job(), c) == ("eligible", {})
    assert status_of(job(salary_text="$20 per hour"), cand()) == ("eligible", {})


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What are your salary expectations?", True),
        ("Desired hourly rate", True),
        ("What is your expected compensation for this internship?", True),
        ("What is your current salary?", False),
        ("Please share your salary history.", False),
        ("What did you earn in your last role?", False),
        ("Why do you want to work here?", False),
    ],
)
def test_detects_salary_expectation_questions(question, expected):
    assert salary.is_salary_expectation(question) is expected


def _profile(**kw) -> ProfileOut:
    return ProfileOut.model_validate({"education": [], "experiences": [], "projects": [], **kw})


def test_salary_answers_follow_the_posting_and_the_minimum():
    posted = job(salary_text="$35 - $45 per hour")
    answer, cites = salary.suggest(posted, _profile(min_hourly_pay=30))
    assert "posted range" in answer and "$35–$45 per hour" in answer
    assert [c["label"] for c in cites] == [
        "Example Labs posting · pay",
        "Candidate Profile · minimum pay",
    ]
    # Range straddles the minimum: never ask for less than the minimum.
    answer, _ = salary.suggest(posted, _profile(min_hourly_pay=40))
    assert "at least $40 per hour" in answer
    # Annual posting: the minimum is stated in the posting's period.
    answer, _ = salary.suggest(job(salary_text="$60K - $90K"), _profile(min_hourly_pay=40))
    assert "at least $83,000 per year" in answer
    # Nothing posted: fall back to the minimum, then the written expectation, then nothing.
    assert "at least $30 per hour" in salary.suggest(job(), _profile(min_hourly_pay=30))[0]
    answer, _ = salary.suggest(job(), _profile(salary_expectation="$30–40/hour"))
    assert answer == "I'm looking for $30–40/hour, depending on the role."
    assert salary.suggest(job(), _profile()) is None


def test_salary_question_is_prefilled_from_the_posting(client, app):
    application = prepare(client, app)
    with app.state.sessionmaker() as db:
        db.execute(
            update(Job)
            .where(Job.id == application["job_id"])
            .values(salary_text="USD 30 to 45 per hour wage")
        )
        db.commit()
    profile = client.get("/api/profile").json()
    assert (
        client.put("/api/profile", json={**profile, "min_hourly_pay": 25}, headers=H).status_code
        == 200
    )

    item = ask(client, application, "What are your salary expectations?")
    assert item["reason"] == "salary" and item["sensitive"] is True
    assert "$30–$45 per hour" in item["suggestion"]
    history = ask(client, application, "What is your current salary?")
    assert history["reason"] == "sensitive" and history["suggestion"] is None

    approved = action(client, item, "approve", {"answer": item["suggestion"]}).json()
    assert approved["status"] == "approved"
    assert approved["answer_id"] is None  # pay is per role: not saved to the answer library
    assert client.get("/api/answers").json() == []
