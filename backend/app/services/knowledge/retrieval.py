"""Retrieval v1: Postgres full-text search over heading-delimited chunks.

Returns the few most relevant chunks for a question, each with its source (file
path and heading trail). Callers pass these to the AI instead of the whole
knowledge base. Embeddings with pgvector can be added behind this same function
when keyword search proves insufficient (see docs/DECISIONS.md D17).
"""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk, KnowledgeFile

MAX_QUERY_TERMS = 30


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    file_id: uuid.UUID
    file_path: str
    heading: str
    content: str
    snippet: str
    score: float


def build_or_query(text: str) -> str | None:
    """Turn free text into a safe ``to_tsquery`` string: ``term1 | term2 | ...``.

    OR semantics suit questions ("Describe a technical challenge you faced"): a chunk
    matching several terms ranks higher, but one missing word doesn't exclude it.
    Only [a-z0-9] survive, so no tsquery operator from user input reaches Postgres.
    """
    terms = []
    for raw in re.findall(r"[A-Za-z0-9]+", text.lower()):
        if len(raw) > 1 and raw not in terms:
            terms.append(raw)
    return " | ".join(terms[:MAX_QUERY_TERMS]) or None


def retrieve(db: Session, user_id: uuid.UUID, text: str, k: int = 5) -> list[RetrievedChunk]:
    q = build_or_query(text)
    if q is None:
        return []
    tsquery = func.to_tsquery("english", q)
    # Normalization 32 maps scores to 0..1 (rank / (rank + 1)) so they're comparable.
    rank = func.ts_rank_cd(KnowledgeChunk.search, tsquery, 32).label("rank")
    snippet = func.ts_headline(
        "english",
        KnowledgeChunk.content,
        tsquery,
        "MaxFragments=2, MaxWords=30, MinWords=8, StartSel=«, StopSel=», FragmentDelimiter= … ",
    ).label("snippet")
    rows = db.execute(
        select(KnowledgeChunk, KnowledgeFile.path, rank, snippet)
        .join(KnowledgeFile, KnowledgeFile.id == KnowledgeChunk.file_id)
        .where(KnowledgeChunk.user_id == user_id, KnowledgeChunk.search.op("@@")(tsquery))
        .order_by(rank.desc(), KnowledgeChunk.position)
        .limit(max(1, min(k, 20)))
    ).all()
    return [
        RetrievedChunk(
            chunk_id=c.id,
            file_id=c.file_id,
            file_path=path,
            heading=c.heading,
            content=c.content,
            snippet=snip,
            score=round(float(r), 4),
        )
        for c, path, r, snip in rows
    ]
