"""Engineering knowledge library: document import, chunking and indexing."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from sqlalchemy.orm import Session

from .. import config, models
from . import pdf_processing
from .extraction import extract_from_pages

log = logging.getLogger(__name__)

CHUNK_CHARS = 900
CHUNK_OVERLAP = 150
HEADING_RE = re.compile(r"^\s*((?:\d+\.)+\d*|\d+\)|[A-Z]\.\d+|SECTION\s+\d+|CLAUSE\s+\d+)\s+\S.{0,120}$", re.IGNORECASE)


def chunk_page(text: str) -> list[tuple[str, str]]:
    """Split page text into (heading, chunk_text) pairs, keeping clause headings."""
    lines = [l.rstrip() for l in text.splitlines()]
    chunks: list[tuple[str, str]] = []
    heading = ""
    buf: list[str] = []
    size = 0

    def flush() -> None:
        nonlocal buf, size
        body = "\n".join(buf).strip()
        if len(body) >= 15:
            chunks.append((heading, body))
        buf, size = [], 0

    for line in lines:
        if not line.strip():
            if size > CHUNK_CHARS * 0.6:
                flush()
            continue
        if HEADING_RE.match(line) and len(line) < 130:
            if size > 200:
                flush()
            heading = line.strip()
        buf.append(line)
        size += len(line) + 1
        if size >= CHUNK_CHARS:
            body = "\n".join(buf)
            chunks.append((heading, body.strip()))
            tail = body[-CHUNK_OVERLAP:]
            buf, size = [tail], len(tail)
    flush()
    return chunks


def summarize_features(extraction: dict) -> dict:
    """Compact feature summary used for reference-drawing comparison."""
    feats = extraction.get("features", [])

    def vals(t: str) -> list[dict]:
        out = []
        for f in feats:
            if f["type"] == t:
                out.append(
                    {
                        "raw": f["raw"],
                        "value": f.get("value"),
                        "label": f.get("label", ""),
                        "upper_dev": f.get("upper_dev"),
                        "lower_dev": f.get("lower_dev"),
                        "fit": f.get("fit", ""),
                        "count": f.get("count"),
                        "page": f["page"],
                    }
                )
        return out

    return {
        "title_block": {k: v.get("value") for k, v in extraction.get("title_block", {}).items()},
        "units": extraction.get("units", {}).get("value"),
        "general_tolerance": extraction.get("general_tolerance", {}).get("value"),
        "materials": extraction.get("materials", []),
        "surface_treatments": extraction.get("surface_treatments", []),
        "threads": vals("thread"),
        "diameters": vals("diameter"),
        "roughness": vals("roughness"),
        "gdt": vals("gdt"),
        "toleranced_linear": [v for v in vals("linear") if v["upper_dev"] is not None or v["fit"]],
        "heat_treatments": sorted({f["label"] for f in feats if f["type"] == "heat_treatment"}),
        "notes": [n["text"] for n in extraction.get("notes", [])][:30],
    }


def index_document(db: Session, doc: models.Document, ocr_mode: str = "auto") -> None:
    """(Re)index a library document. Errors are recorded on the document."""
    path = config.from_relative(doc.file_path)
    try:
        if not path.exists():
            raise pdf_processing.PdfError(f"File missing: {path}")
        pages = pdf_processing.page_plain_text(path)
        db.query(models.Chunk).filter(models.Chunk.document_id == doc.id).delete()
        idx = 0
        for page_no, text in pages:
            for heading, body in chunk_page(text):
                db.add(models.Chunk(document_id=doc.id, chunk_index=idx, page=page_no, heading=heading[:300], text=body))
                idx += 1
        if doc.library == "reference":
            page_texts = pdf_processing.extract_text(path, ocr_mode=ocr_mode)
            extraction = extract_from_pages(page_texts)
            doc.extracted_features = summarize_features(extraction)
        doc.index_status = "indexed" if idx else "no_text"
        doc.index_error = "" if idx else "No text could be extracted (even with OCR)."
        db.commit()
    except Exception as exc:
        log.exception("Indexing failed for document %s", doc.id)
        db.rollback()
        doc = db.get(models.Document, doc.id)
        if doc:
            doc.index_status = "error"
            doc.index_error = str(exc)[:1000]
            db.commit()


def store_upload(data: bytes, subdir: str, original_name: str) -> Path:
    import uuid

    safe = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(original_name).name)[:150] or "document.pdf"
    if not safe.lower().endswith(".pdf"):
        safe += ".pdf"
    target = config.data_path(subdir, f"{uuid.uuid4().hex[:10]}_{safe}")
    target.write_bytes(data)
    return target
