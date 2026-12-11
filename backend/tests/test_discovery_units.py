import asyncio

import httpx
import pytest

from app.services.discovery.base import EmploymentType, PostedDateConfidence
from app.services.discovery.schemas import SourceKind
from app.services.discovery.service import DiscoveryError, parse_identifier
from app.services.discovery.sources.ashby import AshbyAdapter
from app.services.discovery.sources.common import (
    SourceError,
    fetch_json,
    guess_employment_type,
    html_to_text,
)
from app.services.discovery.sources.greenhouse import GreenhouseAdapter
from app.services.discovery.sources.jobright import JobrightAdapter, posted_date
from app.services.discovery.sources.lever import LeverAdapter
from app.services.discovery.sources.simplify import SimplifyAdapter
from tests.discovery_fixtures import FakeBoards, greenhouse_jobs, iso


def run(coro):
    return asyncio.run(coro)


# ---- identifiers ----


@pytest.mark.parametrize(
    ("kind", "raw", "expected"),
    [
        ("greenhouse", "ExampleCorp", "examplecorp"),
        ("greenhouse", "https://job-boards.greenhouse.io/examplecorp/jobs/123", "examplecorp"),
        ("greenhouse", "boards.greenhouse.io/examplecorp", "examplecorp"),
        (
            "greenhouse",
            "https://boards.greenhouse.io/embed/job_board?for=examplecorp",
            "examplecorp",
        ),
        ("lever", "https://jobs.lever.co/examplecorp/abc-123", "examplecorp"),
        ("ashby", "https://jobs.ashbyhq.com/Example.Corp", "Example.Corp"),
        (
            "simplify",
            "https://github.com/SimplifyJobs/Summer2027-Internships",
            "Summer2027-Internships",
        ),
        ("simplify", "Summer2027-Internships", "Summer2027-Internships"),
        (
            "jobright",
            "https://github.com/jobright-ai/2026-Software-Engineer-Internship",
            "2026-Software-Engineer-Internship",
        ),
        ("jobright", "2026-Data-Analysis-Internship", "2026-Data-Analysis-Internship"),
    ],
)
def test_parse_identifier_accepts_board_urls_and_names(kind, raw, expected):
    assert parse_identifier(SourceKind(kind), raw) == expected


@pytest.mark.parametrize(
    ("kind", "raw"),
    [
        ("greenhouse", "https://evil.example.com/examplecorp"),
        ("greenhouse", "https://job-boards.greenhouse.io.evil.com/examplecorp"),
        ("lever", "https://jobs.lever.co@169.254.169.254/x"),  # userinfo trick: host is the IP
        ("lever", "file:///etc/passwd"),
        ("lever", "../admin"),
        ("lever", "a/b"),
        ("lever", "name?x=1"),
        ("ashby", ".."),
        ("ashby", "https://jobs.ashbyhq.com/"),
        ("simplify", "https://github.com/someoneelse/Summer2027-Internships"),
        ("simplify", "Summer2027_Internships/../x"),
        ("jobright", "https://github.com/SimplifyJobs/2026-Software-Engineer-Internship"),
        ("jobright", "https://jobright.ai/jobs"),
        ("jobright", "../README"),
    ],
)
def test_parse_identifier_rejects_other_hosts_and_unsafe_names(kind, raw):
    with pytest.raises(DiscoveryError):
        parse_identifier(SourceKind(kind), raw)


# ---- helpers ----


def test_html_to_text_strips_markup_and_scripts():
    text = html_to_text(
        "<h2>Role</h2><p>Build &amp; ship</p><ul><li>One</li></ul>"
        "<script>alert(1)</script><style>p{}</style>"
    )
    assert "<" not in text and "alert" not in text and "p{}" not in text
    assert "Build & ship" in text and "- One" in text


def test_guess_employment_type():
    assert guess_employment_type("Full-time", "Engineer") == EmploymentType.FULL_TIME
    assert guess_employment_type("Full-time", "Engineering Intern") == EmploymentType.INTERNSHIP
    assert guess_employment_type("PartTime", "Tutor") == EmploymentType.PART_TIME
    assert guess_employment_type(None, "Engineer") is None


def test_fetch_json_does_not_follow_redirects():
    transport = FakeBoards().transport()
    with pytest.raises(SourceError, match="error \\(302\\)"):
        run(fetch_json("https://api.lever.co/v0/postings/redirect", transport=transport))


def test_fetch_json_maps_404_and_caps_size():
    transport = FakeBoards().transport()
    with pytest.raises(SourceError, match="not found"):
        run(fetch_json("https://api.lever.co/v0/postings/missing", transport=transport))
    big = httpx.MockTransport(lambda r: httpx.Response(200, content=b"[" + b"1," * 5000 + b"1]"))
    with pytest.raises(SourceError, match="large"):
        run(fetch_json("https://api.lever.co/x", transport=big, max_bytes=1000))


def test_fetch_json_rejects_non_json():
    bad = httpx.MockTransport(lambda r: httpx.Response(200, content=b"<html>"))
    with pytest.raises(SourceError, match="couldn't read"):
        run(fetch_json("https://api.lever.co/x", transport=bad))


# ---- adapters ----


def test_greenhouse_adapter_normalizes():
    result = run(GreenhouseAdapter(FakeBoards().transport()).fetch_board("examplelabs"))
    assert result.company_name == "Example Labs"
    job = result.jobs[0]
    assert job.source == "greenhouse" and job.board == "examplelabs" and job.source_job_id == "1"
    assert job.posted_date_confidence == PostedDateConfidence.VERIFIED
    assert job.employment_type == EmploymentType.INTERNSHIP
    assert "Build & ship things." in job.description
    assert "<" not in job.description and "alert" not in job.description


def test_lever_adapter_normalizes():
    result = run(LeverAdapter(FakeBoards().transport()).fetch_board("examplelabs"))
    intern, analyst = result.jobs
    assert intern.employment_type == EmploymentType.INTERNSHIP
    assert intern.posted_date_confidence == PostedDateConfidence.VERIFIED
    assert "Requirements" in intern.description and "- SQL" in intern.description
    assert intern.salary_text == "USD 30 to 45 per hour wage"
    assert str(intern.application_url).endswith("/apply")
    assert analyst.remote is True and analyst.employment_type == EmploymentType.FULL_TIME


def test_ashby_adapter_skips_unlisted_jobs():
    result = run(AshbyAdapter(FakeBoards().transport()).fetch_board("examplelabs"))
    assert [j.source_job_id for j in result.jobs] == ["c1"]
    job = result.jobs[0]
    assert job.remote is True and job.salary_text == "$150K - $180K"
    assert job.employment_type == EmploymentType.FULL_TIME


def test_simplify_adapter_keeps_active_recent_listings():
    result = run(SimplifyAdapter(FakeBoards().transport()).fetch_board("Summer2027-Internships"))
    assert sorted(j.source_job_id for j in result.jobs) == ["s-1", "s-4"]
    data = next(j for j in result.jobs if j.source_job_id == "s-4")
    assert data.location == "Remote in USA; Boston, MA" and data.remote is True
    assert all(j.employment_type == EmploymentType.INTERNSHIP for j in result.jobs)


def test_jobright_adapter_reads_the_table_and_skips_unsafe_rows():
    result = run(
        JobrightAdapter(FakeBoards().transport()).fetch_board("2026-Software-Engineer-Internship")
    )
    by_id = {j.source_job_id: j for j in result.jobs}
    # Old, non-jobright, plain-http and duplicate rows are skipped.
    assert sorted(by_id) == ["aaaaaa111111", "bbbbbb222222", "cccccc333333"]
    first, second, third = by_id["aaaaaa111111"], by_id["bbbbbb222222"], by_id["cccccc333333"]
    assert first.company == "Example Labs" and first.remote is False
    assert str(first.application_url) == "https://jobright.ai/jobs/info/aaaaaa111111"  # no utm
    assert second.company == "Example Labs"  # "↳" continues the company above
    assert second.title == "Data Intern | Platform" and second.remote is True
    assert third.remote is False and third.location == "Austin, TX"
    assert all(j.employment_type == EmploymentType.INTERNSHIP for j in result.jobs)
    assert all(j.posted_date_confidence == PostedDateConfidence.INFERRED for j in result.jobs)


def test_jobright_adapter_rejects_a_readme_without_a_table():
    plain = httpx.MockTransport(lambda r: httpx.Response(200, text="# Nothing here"))
    with pytest.raises(SourceError):
        run(JobrightAdapter(plain).fetch_board("2026-Software-Engineer-Internship"))


def test_jobright_dates_take_the_latest_past_year():
    from datetime import UTC, datetime

    now = datetime(2026, 1, 5, tzinfo=UTC)
    assert posted_date("Jan 3", now) == datetime(2026, 1, 3, tzinfo=UTC)
    assert posted_date("Dec 30", now) == datetime(2025, 12, 30, tzinfo=UTC)
    assert posted_date("Feb 30", now) is None
    assert posted_date("yesterday", now) is None


def test_adapter_rejects_unexpected_shape():
    odd = httpx.MockTransport(lambda r: httpx.Response(200, json={"unexpected": True}))
    with pytest.raises(SourceError):
        run(LeverAdapter(odd).fetch_board("examplelabs"))


@pytest.mark.parametrize(
    ("location", "term", "expected"),
    [
        ("San Francisco, CA", "California", True),
        ("Mountain View, CA, United States", "CA", True),
        ("San Jose, California", "California", True),
        ("Chicago, IL", "California", False),  # "ca" inside a word never counts
        ("Toronto, Canada", "California", False),
        ("Brooklyn, NY, United States", "New York", True),
        ("NYC", "New York", True),
        ("Seattle, WA", "Washington", True),
        ("Washington, DC", "Washington", False),  # the state, not the capital
        ("Washington, DC", "District of Columbia", True),
    ],
)
def test_state_preferences_match_names_and_codes(location, term, expected):
    from app.services.discovery.places import matches

    assert matches(location, term) is expected


def test_non_state_preferences_are_left_to_substring_matching():
    from app.services.discovery.places import matches

    assert matches("Austin, TX", "Austin") is None


def test_greenhouse_checks_publication_date_without_treating_recent_edits_as_new_jobs():
    board = greenhouse_jobs(1, 2, 3, 4, 5)
    for job in board["jobs"]:
        job.pop("first_published")
        job["updated_at"] = iso(0.25) if job["id"] != 5 else iso(2)
    details_requested = []

    def transport(request):
        assert request.method == "GET"
        assert request.url.host == "boards-api.greenhouse.io"
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=board)
        job_id = int(request.url.path.rsplit("/", 1)[-1])
        details_requested.append(job_id)
        if job_id == 3:
            return httpx.Response(429)
        return httpx.Response(
            200,
            json={"id": job_id, "first_published": iso(0.5) if job_id == 1 else iso(30)},
        )

    result = run(GreenhouseAdapter(httpx.MockTransport(transport)).fetch_board("examplelabs"))
    assert details_requested == [1, 2, 3]
    fresh, updated, *unknown = result.jobs
    assert (
        fresh.posted_date_confidence
        == updated.posted_date_confidence
        == PostedDateConfidence.VERIFIED
    )
    assert updated.posted_at < fresh.posted_at
    assert all(job.posted_at is None for job in unknown)
