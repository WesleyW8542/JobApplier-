"""Split markdown into heading-delimited chunks for retrieval.

Each chunk keeps its heading trail ("Experience > Example Corp > Highlights") so a
retrieved snippet can always be traced back to where it came from.
"""

import re
from dataclasses import dataclass

MAX_CHUNK_CHARS = 1500
CHUNK_HEADING_LEVELS = 3  # split on #, ## and ###; deeper headings stay inside the chunk

_FRONTMATTER = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.S)  # Obsidian YAML properties
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)  # template guidance, not knowledge
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")  # [[target|alias]] -> alias/target


@dataclass(frozen=True)
class Chunk:
    position: int
    heading: str
    content: str


def _clean(markdown: str) -> str:
    text = _FRONTMATTER.sub("", markdown)
    text = _HTML_COMMENT.sub("", text)
    return _WIKILINK.sub(lambda m: m.group(2) or m.group(1), text)


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]
    parts, current = [], ""
    for para in re.split(r"\n\s*\n", text):
        if current and len(current) + len(para) + 2 > MAX_CHUNK_CHARS:
            parts.append(current)
            current = ""
        current = f"{current}\n\n{para}" if current else para
        while len(current) > MAX_CHUNK_CHARS:  # a single huge paragraph
            parts.append(current[:MAX_CHUNK_CHARS])
            current = current[MAX_CHUNK_CHARS:]
    if current:
        parts.append(current)
    return parts


def chunk_markdown(markdown: str, title: str) -> list[Chunk]:
    """``title`` (usually the file name) heads any text before the first heading."""
    stack: list[tuple[int, str]] = []
    sections: list[tuple[str, list[str]]] = [(title, [])]

    for line in _clean(markdown).splitlines():
        m = _HEADING.match(line)
        if m and len(m.group(1)) <= CHUNK_HEADING_LEVELS:
            level, text = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text))
            sections.append((" > ".join(t for _, t in stack), []))
        else:
            sections[-1][1].append(line)

    chunks: list[Chunk] = []
    for heading, lines in sections:
        body = "\n".join(lines).strip()
        if not body:
            continue
        for piece in _split_long(body):
            chunks.append(Chunk(position=len(chunks), heading=heading[:500], content=piece.strip()))
    return chunks
