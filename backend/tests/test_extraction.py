"""Unit tests for deterministic extraction. All text is synthetic."""

from app.services.documents.extraction import extract
from tests.doc_factory import SAMPLE_RESUME_LINES

RESUME = "\n".join(SAMPLE_RESUME_LINES)


def test_contact_fields():
    r = extract(RESUME, "resume")
    assert r.full_name.value == "Ada Testperson"
    assert r.email.value == "ada@example.com"
    assert r.phone.value == "(555) 010-1234"
    assert r.linkedin_url.value == "https://linkedin.com/in/ada-test"
    assert r.github_url.value == "https://github.com/ada-test"


def test_every_suggestion_cites_its_source_line():
    r = extract(RESUME, "resume")
    assert r.email.source in SAMPLE_RESUME_LINES
    assert r.education[0].source in SAMPLE_RESUME_LINES


def test_skills_found_with_canonical_names():
    skills = extract(RESUME, "resume").skills
    for s in ["Python", "Java", "SQL", "TypeScript", "Git", "Docker", "React", "FastAPI", "PostgreSQL"]:
        assert s in skills
    assert "C" in skills  # single-letter language, but inside the skills section


def test_ambiguous_words_outside_skills_section_are_not_skills():
    # "Spring 2027 term" is a semester, not the Spring framework.
    assert "Spring" not in extract(RESUME, "resume").skills
    text = "Ruby Example\nI'd like to express interest. Go team!\nEDUCATION\nExample University"
    skills = extract(text, "resume").skills
    assert not {"Ruby", "Express", "Go"} & set(skills)


def test_education_entry():
    edu = extract(RESUME, "resume").education[0]
    assert edu.school == "Example State University"
    assert edu.degree == "Bachelor of Science"
    assert edu.field_of_study == "Computer Science"
    assert edu.end_date == "2028-05"
    assert edu.gpa == "3.85/4.00"


def test_school_name_keeps_campus_when_no_state_follows():
    # Known limitation, chosen on purpose: "University of California, Berkeley" must stay whole,
    # so "University, City" without a state keeps the city. The user edits it on review.
    edu = extract("EDUCATION\nUniversity of California, Berkeley\nB.A. in Economics", "resume").education
    assert edu[0].school == "University of California, Berkeley"


def test_year_only_dates_are_not_turned_into_months():
    edu = extract("EDUCATION\nExample University\nM.S. Data Science 2026", "resume").education[0]
    assert edu.degree == "M.S."
    assert edu.end_date is None  # no invented month


def test_transcript_gpa_and_school_without_headers():
    text = "Official Transcript\nExample State University\nStudent: Ada Testperson\nCumulative GPA: 3.91"
    r = extract(text, "transcript")
    assert r.gpa.value == "3.91"
    assert r.education[0].school == "Example State University"
    assert r.email is None  # contact fields aren't pulled from transcripts


def test_website_ignores_degree_abbreviations_and_frameworks():
    text = "Ada Testperson\nB.S. | Node.js | adatest.dev\nEDUCATION\nExample University"
    assert extract(text, "resume").website_url.value == "https://adatest.dev"
    text = "Ada Testperson\nB.S. | Node.js | ada@example.com"
    assert extract(text, "resume").website_url is None


def test_empty_text_warns_about_scans():
    r = extract("", "resume")
    assert r.warnings and "scanned" in r.warnings[0]
