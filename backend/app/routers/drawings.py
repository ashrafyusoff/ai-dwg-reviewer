"""Supplier drawing PDF upload, metadata, rendering, and management."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from .. import config, database, models
from ..services import knowledge, pdf_processing

router = APIRouter(prefix="/api/drawings", tags=["drawings"])


def _serialize(d: models.Drawing) -> dict:
    p = config.from_relative(d.file_path)
    return {
        "id": d.id,
        "file_name": d.file_name,
        "file_size": d.file_size,
        "sha256": d.sha256,
        "page_count": d.page_count,
        "page_sizes": d.page_sizes or [],
        "file_exists": p.exists(),
        "uploaded_at": d.uploaded_at.isoformat() if d.uploaded_at else None,
    }


@router.post("/upload")
async def upload_drawing(file: UploadFile = File(...), db: Session = Depends(database.get_db)) -> dict:
    """Upload a supplier mechanical drawing PDF.

    Does NOT automatically send the drawing to any AI provider; AI processing
    only happens after the user clicks Start Review.
    """
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        page_count = pdf_processing.validate_pdf_bytes(data)
    except pdf_processing.PdfError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    stored = knowledge.store_upload(data, "drawings", file.filename or "drawing.pdf")
    sizes = pdf_processing.page_sizes(stored)
    drawing = models.Drawing(
        file_name=file.filename or stored.name,
        file_path=config.to_relative(stored),
        file_size=len(data),
        sha256=pdf_processing.sha256_file(stored),
        page_count=page_count,
        page_sizes=sizes,
    )
    db.add(drawing)
    db.commit()
    db.refresh(drawing)
    return _serialize(drawing)


@router.get("/{drawing_id}")
def get_drawing(drawing_id: int, db: Session = Depends(database.get_db)) -> dict:
    d = db.get(models.Drawing, drawing_id)
    if not d:
        raise HTTPException(status_code=404, detail="Drawing not found.")
    return _serialize(d)


@router.get("/{drawing_id}/page/{page_no}")
def render_drawing_page(
    drawing_id: int,
    page_no: int,
    dpi: int = Query(default=150, ge=36, le=600),
    db: Session = Depends(database.get_db),
) -> Response:
    d = db.get(models.Drawing, drawing_id)
    if not d:
        raise HTTPException(status_code=404, detail="Drawing not found.")
    path = config.from_relative(d.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original PDF file is missing on disk.")
    try:
        png = pdf_processing.render_page_png(path, page_no, dpi=dpi, cache_key=f"dwg_{d.id}_{d.sha256[:8]}")
    except pdf_processing.PdfError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/{drawing_id}/file")
def download_drawing(drawing_id: int, db: Session = Depends(database.get_db)) -> FileResponse:
    d = db.get(models.Drawing, drawing_id)
    if not d:
        raise HTTPException(status_code=404, detail="Drawing not found.")
    path = config.from_relative(d.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original PDF file is missing on disk.")
    return FileResponse(path, media_type="application/pdf", filename=d.file_name)


@router.delete("/{drawing_id}")
def delete_drawing(drawing_id: int, db: Session = Depends(database.get_db)) -> dict:
    d = db.get(models.Drawing, drawing_id)
    if not d:
        raise HTTPException(status_code=404, detail="Drawing not found.")
    path = config.from_relative(d.file_path)
    db.delete(d)
    db.commit()
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
    return {"deleted": True, "id": drawing_id}
