"""Hybrid local retrieval (RAG) over the engineering knowledge library.

Scoring combines:
- BM25 keyword relevance (rank_bm25), and
- a local semantic-similarity signal: TF-IDF cosine similarity over word
  n-grams and character n-grams (robust to part-number / spelling variants),
  projected with LSA (TruncatedSVD) when the corpus is large enough.

Documents are first filtered by explicit applicability (user selection or
metadata match on part category / platform / product) so irrelevant documents
are not retrieved merely because they share words. Every result keeps its
source document, revision, page and clause heading.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.pipeline import FeatureUnion
from sqlalchemy.orm import Session

from .. import models

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "with", "be", "is", "are", "shall",
    "by", "as", "at", "from", "this", "that", "it", "all", "any", "must", "should", "will", "not",
}


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOP and len(t) > 1]


def _split_values(v: str) -> set[str]:
    return {s.strip().lower() for s in re.split(r"[,;/|]", v or "") if s.strip()}


def _match(doc_value: str, review_value: str) -> bool | None:
    """True if match, False if conflict, None if either side unspecified."""
    a, b = _split_values(doc_value), _split_values(review_value)
    if not a or not b:
        return None
    if a & b:
        return True
    # tolerant contains-match (e.g. "mounting plate" vs "plate")
    for x in a:
        for y in b:
            if x in y or y in x:
                return True
    return False


def applicability(doc: models.Document, ctx: dict) -> tuple[bool, list[str]]:
    """Explicit metadata applicability: at least one match and no conflicts."""
    reasons, conflict = [], False
    for field, label in (("part_category", "part category"), ("platform", "machine platform"), ("product", "product")):
        m = _match(getattr(doc, field, ""), ctx.get(field, ""))
        if m is True:
            reasons.append(label)
        elif m is False:
            conflict = True
    return (bool(reasons) and not conflict), reasons


@dataclass
class RetrievedChunk:
    chunk_id: int
    document_id: int
    title: str
    doc_number: str
    revision: str
    library: str
    doc_type: str
    approval_status: str
    page: int
    heading: str
    text: str
    score: float
    keyword_score: float
    semantic_score: float
    inclusion: str

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        for k in ("score", "keyword_score", "semantic_score"):
            d[k] = round(float(d[k]), 4)
        return d


def candidate_documents(db: Session, ctx: dict, selected_ids: list[int], auto_include: bool, library: str | None = None) -> dict[int, tuple[models.Document, str]]:
    q = db.query(models.Document).filter(models.Document.index_status == "indexed")
    if library:
        q = q.filter(models.Document.library == library)
    out: dict[int, tuple[models.Document, str]] = {}
    for doc in q.all():
        if doc.id in selected_ids:
            out[doc.id] = (doc, "selected by reviewer")
        elif auto_include:
            ok, reasons = applicability(doc, ctx)
            if ok:
                out[doc.id] = (doc, "metadata match: " + ", ".join(reasons))
    return out


def hybrid_search(
    db: Session,
    query: str,
    docs: dict[int, tuple[models.Document, str]],
    top_k: int = 12,
    min_score: float = 0.08,
    keyword_weight: float = 0.5,
    semantic_weight: float = 0.5,
    ctx: dict | None = None,
    per_doc_min: int = 1,
) -> list[RetrievedChunk]:
    if not docs or not query.strip():
        return []
    chunks = db.query(models.Chunk).filter(models.Chunk.document_id.in_(list(docs.keys()))).all()
    if not chunks:
        return []
    corpus = [f"{c.heading}\n{c.text}" for c in chunks]
    tokens = [tokenize(t) or ["_empty_"] for t in corpus]
    q_tokens = tokenize(query)
    bm25 = BM25Okapi(tokens)
    kw = np.array(bm25.get_scores(q_tokens), dtype=float) if q_tokens else np.zeros(len(chunks))
    kw_norm = kw / kw.max() if kw.max() > 0 else kw

    vec = FeatureUnion(
        [
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"(?u)\b[\w.\-/]+\b")),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
        ]
    )
    try:
        mat = vec.fit_transform(corpus + [query])
        if mat.shape[0] > 60 and mat.shape[1] > 120:
            svd = TruncatedSVD(n_components=min(100, mat.shape[0] - 1), random_state=0)
            dense = svd.fit_transform(mat)
            sem = cosine_similarity(dense[-1:], dense[:-1])[0]
        else:
            sem = cosine_similarity(mat[-1], mat[:-1])[0]
        sem = np.clip(sem, 0, 1)
    except ValueError:
        sem = np.zeros(len(chunks))

    ctx = ctx or {}
    results: list[RetrievedChunk] = []
    for i, c in enumerate(chunks):
        doc, inclusion = docs[c.document_id]
        score = keyword_weight * kw_norm[i] + semantic_weight * sem[i]
        # metadata boost for explicitly matching context
        ok, reasons = applicability(doc, ctx)
        if ok:
            score += 0.05 * len(reasons)
        results.append(
            RetrievedChunk(
                chunk_id=c.id,
                document_id=doc.id,
                title=doc.title,
                doc_number=doc.doc_number or doc.drawing_number,
                revision=doc.revision,
                library=doc.library,
                doc_type=doc.doc_type,
                approval_status=doc.approval_status,
                page=c.page,
                heading=c.heading,
                text=c.text,
                score=float(score),
                keyword_score=float(kw_norm[i]),
                semantic_score=float(sem[i]),
                inclusion=inclusion,
            )
        )
    results.sort(key=lambda r: r.score, reverse=True)
    picked: list[RetrievedChunk] = []
    # guarantee each explicitly selected document contributes its best chunk(s)
    seen_docs: dict[int, int] = {}
    for r in results:
        if r.inclusion.startswith("selected") and seen_docs.get(r.document_id, 0) < per_doc_min:
            picked.append(r)
            seen_docs[r.document_id] = seen_docs.get(r.document_id, 0) + 1
    for r in results:
        if len(picked) >= top_k:
            break
        if r in picked or r.score < min_score:
            continue
        picked.append(r)
    picked.sort(key=lambda r: r.score, reverse=True)
    return picked[:max(top_k, len([p for p in picked if p.inclusion.startswith('selected')]))]


def search_lessons(db: Session, ctx: dict, query: str, top_k: int = 6) -> list[dict]:
    lessons = db.query(models.Lesson).all()
    if not lessons:
        return []
    scored = []
    q = set(tokenize(query))
    for l in lessons:
        text = " ".join([l.title, l.original_issue, l.problem_description, l.root_cause, l.lessons_learned, l.part_category])
        toks = set(tokenize(text))
        overlap = len(q & toks) / (len(q) + 1e-9) if q else 0.0
        m_part = _match(l.part_category, ctx.get("part_category", ""))
        m_plat = _match(l.platform, ctx.get("platform", ""))
        if m_part is False and m_plat is not True:
            continue
        score = overlap + (0.4 if m_part else 0) + (0.2 if m_plat else 0) + (0.1 if _match(l.supplier, ctx.get("supplier", "")) else 0)
        if score >= 0.25:
            scored.append((score, l))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "lesson_id": l.id,
            "title": l.title,
            "part_category": l.part_category,
            "platform": l.platform,
            "original_issue": l.original_issue,
            "root_cause": l.root_cause,
            "lessons_learned": l.lessons_learned,
            "final_decision": l.final_decision,
            "score": round(s, 3),
        }
        for s, l in scored[:top_k]
    ]
