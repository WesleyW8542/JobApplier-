from datetime import UTC, datetime

from app.services.discovery.base import NormalizedJob, PostedDateConfidence, job_fingerprint


def test_same_posting_across_sources_matches():
    a = job_fingerprint("Acme, Inc.", "Software Engineer Intern (Summer 2027)", "New York, NY")
    b = job_fingerprint("ACME", "Software Engineer Intern", "new york ny")
    assert a == b


def test_different_roles_do_not_match():
    a = job_fingerprint("Acme", "Software Engineer Intern", "New York, NY")
    b = job_fingerprint("Acme", "Data Engineer Intern", "New York, NY")
    assert a != b


def test_different_locations_do_not_match():
    a = job_fingerprint("Acme", "Software Engineer Intern", "New York, NY")
    b = job_fingerprint("Acme", "Software Engineer Intern", "Seattle, WA")
    assert a != b


def test_posted_date_defaults_to_unknown():
    job = NormalizedJob(
        source="test",
        board="test",
        source_job_id="1",
        company="Example Corp",
        title="Software Engineer Intern",
        application_url="https://example.com/jobs/1",
        discovered_at=datetime.now(UTC),
    )
    # Discovery time alone must never be treated as a verified posting date.
    assert job.posted_at is None
    assert job.posted_date_confidence is PostedDateConfidence.UNKNOWN
