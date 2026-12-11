"""Pure-function tests: path rules, chunking, query building. No database."""

import pytest

from app.services.knowledge.chunking import MAX_CHUNK_CHARS, chunk_markdown
from app.services.knowledge.paths import InvalidPathError, normalize_path
from app.services.knowledge.retrieval import build_or_query


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Projects/Job Tracker", "Projects/Job Tracker.md"),
        ("/a//b.md", "a/b.md"),
        ("notes\\work.md", "notes/work.md"),
        ("ok/file.MD", "ok/file.MD"),
        ("Stories (STAR) & notes", "Stories (STAR) & notes.md"),
    ],
)
def test_normalize_path_accepts(raw, expected):
    assert normalize_path(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "../etc/passwd", "a/./b", ".obsidian/x", "a/../b", "x/ y", "trailing./x",
     "a/b/c/d/e/f/g.md", "x" * 300, "con<tro>l", "-dash"],
)
def test_normalize_path_rejects(raw):
    with pytest.raises(InvalidPathError):
        normalize_path(raw)


SAMPLE = """---
tags: [career]
---
Intro line about me.

# Experience
## Example Corp
Built APIs with FastAPI and PostgreSQL. See [[Projects/Job Tracker|my tracker]].
#### Detail
Deep detail stays inside.
<!-- private note -->
## Other Co
Did other things.
# Projects
"""


def test_chunking_by_heading_trail():
    chunks = chunk_markdown(SAMPLE, "experience")
    headings = [c.heading for c in chunks]
    assert headings == ["experience", "Experience > Example Corp", "Experience > Other Co"]
    example = chunks[1].content
    assert "FastAPI and PostgreSQL" in example
    assert "Deep detail stays inside." in example  # deeper headings don't split
    assert "my tracker" in example and "[[" not in example  # wikilink -> alias
    assert "private note" not in example and "tags:" not in chunks[0].content
    assert [c.position for c in chunks] == [0, 1, 2]


def test_long_sections_are_split_by_paragraph():
    para = "word " * 200  # ~1000 chars
    chunks = chunk_markdown("# Big\n" + "\n\n".join([para] * 4), "f")
    assert len(chunks) > 1
    assert all(len(c.content) <= MAX_CHUNK_CHARS for c in chunks)
    assert all(c.heading == "Big" for c in chunks)


def test_empty_file_has_no_chunks():
    assert chunk_markdown("", "x") == []
    assert chunk_markdown("# Only a heading\n", "x") == []


def test_or_query_strips_operators():
    assert build_or_query("Why FastAPI? & | ! :* 'drop'") == "why | fastapi | drop"
    assert build_or_query("!!! ???") is None
    assert build_or_query("a b c") is None  # single letters dropped
    assert build_or_query("go go GO") == "go"
