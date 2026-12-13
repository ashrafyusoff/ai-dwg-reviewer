"""Engineering Standards Library, Reference Drawing Library, RAG search preview, and Lessons Learned."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, database, models
from ..services import knowledge, pdf_processing, retrieval, settings_service

router = APIRouter(prefix="/api", tags=["knowledge"])


def _doc_dict(d: models.Document, chunk_count: int | None = None) -> dict:
    path = config.from_relative(d.file_path)
    return {
        "id": d.id,
        "library": d.library,
        "doc_type": d.doc_type,
        "title": d.title,
        "doc_number": d.doc_number,
        "revision": d.revision,
        "category": d.category,
        "product": d.product,
        "platform": d.platform,
        "part_category": d.part_category,
        "supplier": d.supplier,
        "project": d.project,
        "drawing_number": d.drawing_number,
        "approval_status": d.approval_status,
        "approval_date": d.approval_date,
        "effective_date": d.effective_date,
        "notes": d.notes,
        "tags": d.tags or [],
        "file_name": d.file_name,
        "file_size": d.file_size,
        "page_count": d.page_count,
        "file_exists": path.exists(),
        "index_status": d.index_status,
        "index_error": d.index_error,
        "extracted_features": d.extracted_features or {},
        "chunk_count": chunk_count if chunk_count is not None else len(d.chunks),
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


@router.get("/documents")
def list_documents(
    library: str | None = None,
    q: str | None = None,
    part_category: str | None = None,
    platform: str | None = None,
    approval_status: str | None = None,
    db: Session = Depends(database.get_db),
) -> list[dict]:
    query = db.query(models.Document).order_by(models.Document.updated_at.desc())
    if library:
        query = query.filter(models.Document.library == library)
    if approval_status:
        query = query.filter(models.Document.approval_status == approval_status)
    docs = query.all()
    if q:
        ql = q.lower()
        docs = [
            d
            for d in docs
            if ql in " ".join([d.title, d.doc_number, d.drawing_number, d.category, d.product, d.platform, d.part_category, d.supplier, d.project, d.notes]).lower()
        ]
    if part_category:
        pl = part_category.lower()
        docs = [d for d in docs if pl in (d.part_category or "").lower()]
    if platform:
        pl = platform.lower()
        docs = [d for d in docs if pl in (d.platform or "").lower()]
    return [_doc_dict(d) for d in docs]


@router.post("/documents")
async def upload_document(
    file: UploadFile = File(...),
    library: str = Form(...),  # standard | reference
    title: str = Form(...),
    doc_type: str = Form("standard"),
    doc_number: str = Form(""),
    revision: str = Form(""),
    category: str = Form(""),
    product: str = Form(""),
    platform: str = Form(""),
    part_category: str = Form(""),
    supplier: str = Form(""),
    project: str = Form(""),
    drawing_number: str = Form(""),
    approval_status: str = Form(""),
    approval_date: str = Form(""),
    effective_date: str = Form(""),
    notes: str = Form(""),
    tags: str = Form(""),
    db: Session = Depends(database.get_db),
) -> dict:
    if library not in ("standard", "reference"):
        raise HTTPException(status_code=400, detail="library must be 'standard' or 'reference'.")
    data = await file.read()
    try:
        page_count = pdf_processing.validate_pdf_bytes(data)
    except pdf_processing.PdfError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    subdir = "standards" if library == "standard" else "reference_drawings"
    stored = knowledge.store_upload(data, subdir, file.filename or "document.pdf")
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    doc = models.Document(
        library=library,
        doc_type=doc_type,
        title=title.strip() or (file.filename or "Untitled"),
        doc_number=doc_number.strip(),
        revision=revision.strip(),
        category=category.strip(),
        product=product.strip(),
        platform=platform.strip(),
        part_category=part_category.strip(),
        supplier=supplier.strip(),
        project=project.strip(),
        drawing_number=drawing_number.strip(),
        approval_status=approval_status.strip(),
        approval_date=approval_date.strip(),
        effective_date=effective_date.strip(),
        notes=notes.strip(),
        tags=tag_list,
        file_name=file.filename or stored.name,
        file_path=config.to_relative(stored),
        file_size=len(data),
        sha256=pdf_processing.sha256_file(stored),
        page_count=page_count,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    pdf_cfg = settings_service.get_setting(db, "pdf")
    knowledge.index_document(db, doc, ocr_mode=pdf_cfg.get("ocr_mode", "auto"))
    db.refresh(doc)
    return _doc_dict(doc)


class DocumentUpdate(BaseModel):
    title: str | None = None
    doc_type: str | None = None
    doc_number: str | None = None
    revision: str | None = None
    category: str | None = None
    product: str | None = None
    platform: str | None = None
    part_category: str | None = None
    supplier: str | None = None
    project: str | None = None
    drawing_number: str | None = None
    approval_status: str | None = None
    approval_date: str | None = None
    effective_date: str | None = None
    notes: str | None = None
    tags: list[str] | None = None


@router.get("/documents/{doc_id}")
def get_document(doc_id: int, db: Session = Depends(database.get_db)) -> dict:
    doc = db.get(models.Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    data = _doc_dict(doc)
    data["chunks"] = [
        {"id": c.id, "page": c.page, "heading": c.heading, "text": c.text}
        for c in sorted(doc.chunks, key=lambda x: x.chunk_index)
    ]
    return data


@router.patch("/documents/{doc_id}")
def update_document(doc_id: int, payload: DocumentUpdate, db: Session = Depends(database.get_db)) -> dict:
    doc = db.get(models.Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(doc, k, v)
    db.commit()
    db.refresh(doc)
    return _doc_dict(doc)


@router.post("/documents/{doc_id}/reindex")
def reindex_document(doc_id: int, db: Session = Depends(database.get_db)) -> dict:
    doc = db.get(models.Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    pdf_cfg = settings_service.get_setting(db, "pdf")
    knowledge.index_document(db, doc, ocr_mode=pdf_cfg.get("ocr_mode", "auto"))
    db.refresh(doc)
    return _doc_dict(doc)


@router.get("/documents/{doc_id}/page/{page_no}")
def render_doc_page(
    doc_id: int,
    page_no: int,
    dpi: int = Query(default=140, ge=36, le=400),
    db: Session = Depends(database.get_db),
) -> Response:
    doc = db.get(models.Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = config.from_relative(doc.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Document file is missing on disk.")
    try:
        png = pdf_processing.render_page_png(path, page_no, dpi=dpi, cache_key=f"doc_{doc.id}_{doc.sha256[:8]}")
    except pdf_processing.PdfError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/documents/{doc_id}/file")
def download_document(doc_id: int, db: Session = Depends(database.get_db)) -> FileResponse:
    doc = db.get(models.Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = config.from_relative(doc.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Document file is missing on disk.")
    return FileResponse(path, media_type="application/pdf", filename=doc.file_name)


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, db: Session = Depends(database.get_db)) -> dict:
    doc = db.get(models.Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = config.from_relative(doc.file_path)
    db.delete(doc)
    db.commit()
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
    return {"deleted": True, "id": doc_id}


class SearchRequest(BaseModel):
    query: str
    library: str | None = None
    product: str = ""
    platform: str = ""
    part_category: str = ""
    selected_ids: list[int] = []
    auto_include: bool = True
    top_k: int = 10


@router.post("/knowledge/search")
def search_knowledge(payload: SearchRequest, db: Session = Depends(database.get_db)) -> dict:
    """Hybrid BM25 + semantic search preview over the local knowledge library."""
    ctx = {"product": payload.product, "platform": payload.platform, "part_category": payload.part_category}
    if payload.selected_ids or any(ctx.values()):
        docs = retrieval.candidate_documents(db, ctx, payload.selected_ids, payload.auto_include, library=payload.library)
    else:
        q = db.query(models.Document).filter(models.Document.index_status == "indexed")
        if payload.library:
            q = q.filter(models.Document.library == payload.library)
        docs = {d.id: (d, "library search") for d in q.all()}
    ret_cfg = settings_service.get_setting(db, "retrieval")
    chunks = retrieval.hybrid_search(
        db,
        payload.query,
        docs,
        top_k=payload.top_k,
        min_score=float(ret_cfg.get("min_score", 0.05)),
        keyword_weight=float(ret_cfg.get("keyword_weight", 0.5)),
        semantic_weight=float(ret_cfg.get("semantic_weight", 0.5)),
        ctx=ctx,
    )
    lessons = retrieval.search_lessons(db, ctx, payload.query)
    return {"chunks": [c.to_dict() for c in chunks], "lessons": lessons}


# ------------------------------------------------------------------ Lessons Learned
class LessonPayload(BaseModel):
    title: str
    product: str = ""
    platform: str = ""
    part_category: str = ""
    supplier: str = ""
    drawing_number: str = ""
    original_issue: str = ""
    problem_description: str = ""
    root_cause: str = ""
    supplier_correction: str = ""
    final_decision: str = ""
    lessons_learned: str = ""
    source_review_id: int | None = None


def _lesson_dict(l: models.Lesson) -> dict:
    return {
        "id": l.id,
        "title": l.title,
        "product": l.product,
        "platform": l.platform,
        "part_category": l.part_category,
        "supplier": l.supplier,
        "drawing_number": l.drawing_number,
        "original_issue": l.original_issue,
        "problem_description": l.problem_description,
        "root_cause": l.root_cause,
        "supplier_correction": l.supplier_correction,
        "final_decision": l.final_decision,
        "lessons_learned": l.lessons_learned,
        "source_review_id": l.source_review_id,
        "created_at": l.created_at.isoformat() if l.created_at else None,
    }


@router.get("/lessons")
def list_lessons(q: str | None = None, db: Session = Depends(database.get_db)) -> list[dict]:
    items = db.query(models.Lesson).order_by(models.Lesson.created_at.desc()).all()
    if q:
        ql = q.lower()
        items = [
            l
            for l in items
            if ql in " ".join([l.title, l.original_issue, l.problem_description, l.root_cause, l.lessons_learned, l.part_category, l.platform, l.supplier]).lower()
        ]
    return [_lesson_dict(l) for l in items]


@router.post("/lessons")
def create_lesson(payload: LessonPayload, db: Session = Depends(database.get_db)) -> dict:
    l = models.Lesson(**payload.model_dump())
    db.add(l)
    db.commit()
    db.refresh(l)
    return _lesson_dict(l)


@router.patch("/lessons/{lesson_id}")
def update_lesson(lesson_id: int, payload: LessonPayload, db: Session = Depends(database.get_db)) -> dict:
    l = db.get(models.Lesson, lesson_id)
    if not l:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    for k, v in payload.model_dump().items():
        setattr(l, k, v)
    db.commit()
    db.refresh(l)
    return _lesson_dict(l)


@router.delete("/lessons/{lesson_id}")
def delete_lesson(lesson_id: int, db: Session = Depends(database.get_db)) -> dict:
    l = db.get(models.Lesson, lesson_id)
    if not l:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    db.delete(l)
    db.commit()
    return {"deleted": True, "id": lesson_id}
