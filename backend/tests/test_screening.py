"""Eligibility screening (M19): requirement reading, posting fetches, the screening pass.

All postings here are synthetic. Fetches go to an httpx MockTransport, never the network.
"""

import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.models.jobs import Job
from app.models.matching import JobMatch
from app.services.automation import queue
from app.services.matching.rules import Candidate, evaluate
from app.services.screening import requirements as reqs
from app.services.screening import service as screening
from app.services.screening.postings import Fetcher
from app.services.screening.score import band, score
from tests.test_matches_api import handler as board_handler
from tests.test_matches_api import setup_user

SWE = (
    "About the role\nYou'll build backend services and web features.\n"
    "Minimum qualifications\nCurrently pursuing a Bachelor's degree in Computer Science or a "
    "related field.\nExperience with Python or Java, data structures and algorithms, Git.\n"
    "Preferred qualifications\nPhD research experience in machine learning."
)
PHD_ONLY = (
    "Minimum qualifications\nCurrently enrolled in a PhD program in Computer Science or a "
    "related field.\nPublications at top ML venues."
)


def job(**kw) -> Job:
    base = dict(
        title="Software Engineer Intern",
        company="Example",
        location="New York, NY",
        description="",
        status="open",
        employment_type="internship",
    )
    return Job(**{**base, **kw})


def undergrad(**kw) -> Candidate:
    return Candidate(
        skills=["Python"],
        graduation_year=2028,
        graduation=(2028, 5),
        degree_level="bachelor",
        field_of_study="Computer Science",
        countries=["United States"],
        target_seasons=["summer 2027"],
        internships_only=True,
        **kw,
    )


def checks(j: Job, c: Candidate) -> tuple[str, dict[str, str]]:
    status, found, _, _ = evaluate(j, c)
    return status, {ch["check"]: ch["result"] for ch in found}


# ---- mandatory requirements -------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "description", "check"),
    [
        ("PhD Intern - AI Research", "", "degree"),
        ("Software Engineering Intern - MS/PhD - Systems", "", "degree"),
        ("Machine Learning Engineer Intern - Masters", "", "degree"),
        ("Research Intern", PHD_ONLY, "degree"),
        ("SWE Intern", "Requirements\nGraduating between December 2026 and June 2027.", "graduation"),
        ("SWE Intern", "Requirements\n3+ years of professional experience with Java.", "experience"),
        ("Intern", "Requirements\nPursuing a degree in Mechanical or Electrical Engineering.", "major"),
        ("Software Engineer Intern (Summer 2026)", "", "season"),
        ("Software Engineer, New Grad 2027", "", "employment_type"),
        ("Software Development Engineer Apprentice", "", "employment_type"),
        ("SWE Intern", "We are no longer accepting applications for this role.", "accepting"),
    ],
)  # fmt: skip
def test_mandatory_requirements_reject_with_an_excerpt(title, description, check):
    status, found, _, _ = evaluate(job(title=title, description=description), undergrad())
    failed = [c for c in found if c["result"] == "fail"]
    assert status == "ineligible" and failed[0]["check"] == check, found
    assert failed[0].get("excerpt") or check == "country"


def test_preferred_qualifications_never_reject():
    status, found = checks(job(description=SWE), undergrad())
    assert status == "eligible", found
    assert found["degree"] == "pass"  # the PhD is only preferred


@pytest.mark.parametrize(
    "description",
    [
        "Requirements\nCurrently pursuing a BS, MS or PhD in Computer Science.",
        "Requirements\n2+ years of programming experience through coursework or projects.",
        "Requirements\nPursuing a degree in Computer Science, Computer Engineering or a "
        "related field.",
        "Open to students in the class of 2028 or 2029.",
        "Requirements\nMust be returning to school after the internship.",
        "This Summer 2027 internship runs 12 weeks.",
    ],
)
def test_requirements_an_undergraduate_meets_pass(description):
    assert checks(job(description=description), undergrad())[0] == "eligible"


def test_master_data_is_not_a_masters_degree():
    assert reqs.read("Master Data Management Analyst Intern", "").degree is None


def test_country_limits_use_the_location():
    c = undergrad()
    assert checks(job(location="Toronto, ON"), c) == ("ineligible", {"country": "fail"})
    assert checks(job(location="Toronto, ON; New York, NY"), c)[0] == "eligible"
    assert checks(job(location="Remote"), c)[0] == "eligible"  # unknown country: allowed
    assert checks(job(location="Bengaluru, India"), undergrad())[0] == "ineligible"
    # No country limit set: anywhere is fine.
    open_world = Candidate(graduation=(2028, 5), degree_level="bachelor")
    assert checks(job(location="Toronto, ON"), open_world)[0] == "eligible"


def test_unknown_profile_facts_ask_instead_of_rejecting():
    status, found = checks(job(title="PhD Intern"), Candidate())
    assert status == "needs_review" and found == {"degree": "review"}


# ---- relevance score -------------------------------------------------------------------


INTERESTS = ["Software Engineering", "Backend Engineering", "Artificial Intelligence"]


def test_relevance_scores_and_bands():
    def s(title, description=""):
        return score(title, description, interests=INTERESTS, skills=["Python", "Java"]).value

    assert s("Software Engineer Intern") >= 75
    assert s("Software Engineer Intern", SWE) >= 85
    assert s("Machine Learning Engineer Intern") >= 75
    assert 55 <= s("Engineering Intern", SWE) < 75  # generic title, coding posting: review
    assert s("Engineering Intern") < 55
    assert s("Marketing Intern") == 0
    assert s("Electrical Design and Embedded Software Intern", "Design PCBs.") < 55
    assert [band(v, 75, 55) for v in (90, 75, 60, 54)] == [
        "relevant",
        "relevant",
        "review",
        "not_relevant",
    ]


# ---- posting fetches -------------------------------------------------------------------


def _handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url == "https://boards-api.greenhouse.io/v1/boards/acme/jobs/11":
        return httpx.Response(200, json={"content": "&lt;p&gt;Build APIs in Python.&lt;/p&gt;"})
    if url == "https://boards-api.greenhouse.io/v1/boards/acme/jobs/12":
        return httpx.Response(404)
    if url.startswith("https://api.lever.co/v0/postings/acme/"):
        return httpx.Response(
            200,
            json={
                "descriptionPlain": "Join the platform team.",
                "lists": [{"text": "Requirements", "content": "<li>PhD in CS</li>"}],
            },
        )
    if url == "https://api.ashbyhq.com/posting-api/job-board/acme":
        return httpx.Response(
            200, json={"jobs": [{"id": "1" * 8 + "-1111-1111-1111-" + "1" * 12,
                                 "descriptionPlain": "Ashby role."}]}
        )  # fmt: skip
    if url == "https://api.smartrecruiters.com/v1/companies/Acme/postings/7440001":
        return httpx.Response(
            200, json={"jobAd": {"sections": {"q": {"title": "Qualifications", "text": "<p>Go</p>"}}}}
        )  # fmt: skip
    if url.startswith("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/"):
        return httpx.Response(200, json={"jobPostingInfo": {"jobDescription": "<p>Workday</p>"}})
    if url.startswith("https://slow.wd1.myworkdayjobs.com/"):
        return httpx.Response(429)
    if "hcmRestApi" in url:
        return httpx.Response(200, json={"items": [{"ExternalDescriptionStr": "<p>Oracle</p>"}]})
    if url == "https://careers.example.com/jobs/1":
        return httpx.Response(301, headers={"location": "https://careers.example.com/jobs/1/view"})
    if url == "https://careers.example.com/jobs/1/view":
        ld = {"@type": "JobPosting", "description": "<p>Schema.org posting.</p>"}
        html = f'<script type="application/ld+json">{json.dumps(ld)}</script>'
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})
    raise AssertionError(f"unexpected request {url}")


def _fetch(urls: list[str]):
    async def go():
        async with Fetcher(httpx.MockTransport(_handler)) as fetcher:
            return await fetcher.many(urls)

    return asyncio.run(go())


def test_postings_come_from_each_systems_public_data():
    ashby = "https://jobs.ashbyhq.com/acme/" + "1" * 8 + "-1111-1111-1111-" + "1" * 12
    results = _fetch(
        [
            "https://job-boards.greenhouse.io/acme/jobs/11",
            "https://job-boards.greenhouse.io/acme/jobs/12",
            "https://jobs.lever.co/acme/" + "a" * 8 + "-aaaa-aaaa-aaaa-" + "a" * 12,
            ashby,
            "https://jobs.ashbyhq.com/acme/" + "2" * 8 + "-2222-2222-2222-" + "2" * 12,
            "https://jobs.smartrecruiters.com/Acme/7440001-software-intern",
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/NY/Intern_R1",
            "https://ex.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/123",
            "https://careers.example.com/jobs/1",
        ]
    )
    summary = [(r.status, r.text[:25]) for r in results]
    assert summary == [
        ("fetched", "Build APIs in Python."),
        ("closed", ""),
        ("fetched", "Join the platform team.\n\n"),
        ("fetched", "Ashby role."),
        ("closed", ""),  # no longer on the board
        ("fetched", "Qualifications\nGo"),
        ("fetched", "Workday"),
        ("fetched", "Oracle"),
        ("fetched", "Schema.org posting."),
    ]


def test_rate_limits_are_respected_and_private_hosts_refused():
    results = _fetch(
        [
            "https://slow.wd1.myworkdayjobs.com/en-US/Careers/job/NY/A_R1",
            "https://slow.wd1.myworkdayjobs.com/en-US/Careers/job/NY/B_R2",  # not even asked
            "http://127.0.0.1/admin",
            "https://jobright.ai/jobs/info/abc",  # a job board, not the employer
        ]
    )
    assert [r.status for r in results] == ["retry", "retry", "unavailable", "unavailable"]


# ---- the screening pass ----------------------------------------------------------------


def test_screening_fetches_list_postings_and_rejects_phd_only_roles(app, client):
    app.state.discovery_transport = httpx.MockTransport(board_handler)
    setup_user(client)
    prefs = {"min_score": 0, "countries": ["United States"], "internships_only": True}
    assert (
        client.put(
            "/api/jobs/preferences", json=prefs, headers={"Origin": "http://localhost:3000"}
        ).status_code
        == 200
    )  # noqa: E501
    from tests.test_automation import user_id

    uid = user_id(app, "ada@example.com")
    with app.state.sessionmaker() as db:
        jobs = {j.title: j for j in db.scalars(select(Job))}
        now = queue.now()
        swe, phd = jobs["Software Engineer Intern"], jobs["Data Engineer Intern"]
        for j, n in ((swe, 11), (phd, 13)):
            j.description, j.description_status = "", None
            j.posted_at, j.posted_date_confidence = now - timedelta(days=1), "verified"
            j.application_url = f"https://job-boards.greenhouse.io/acme/jobs/{n}"
        swe_id, phd_id = swe.id, phd.id
        db.commit()

    def handler(request):
        if request.url.path.endswith("/13"):
            return httpx.Response(200, json={"content": PHD_ONLY})
        return _handler(request)

    with app.state.sessionmaker() as db:
        out = screening.run(db, uid, transport=httpx.MockTransport(handler))
        assert out["descriptions_fetched"] == 2
        by_job = {m.job_id: m for m in db.scalars(select(JobMatch).where(JobMatch.user_id == uid))}
        assert by_job[phd_id].eligibility_status == "ineligible"
        assert by_job[swe_id].eligibility_status == "eligible"
        assert by_job[swe_id].relevance == "relevant" and by_job[swe_id].relevance_score >= 75
        assert db.get(Job, swe_id).description == "Build APIs in Python."
        # Fetched once: the next pass has nothing to fetch.
        assert (
            screening.run(db, uid, transport=httpx.MockTransport(handler))["descriptions_fetched"]
            == 0
        )
