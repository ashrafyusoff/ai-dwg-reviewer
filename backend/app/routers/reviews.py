"""Drawing Reviews router: lifecycle, background execution, human verification, PDF report, and metadata presets."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, database, models
from ..services import auth_service, report_generator, review_engine, settings_service, storage
from ..services.rule_engine import DOUBLE_CHECK, FAIL, NOT_CHECKED, PASS, STATUSES

router = APIRouter(prefix="/api", tags=["reviews"])

FINAL_DECISIONS = [
    "Approved",
    "Approved with comments",
    "Revision required",
    "Rejected",
    "Pending further verification",
]


def _finding_dict(f: models.Finding) -> dict:
    return {
        "id": f.id,
        "review_id": f.review_id,
        "seq": f.seq,
        "run": f.run,
        "source": f.source,
        "category": f.category,
        "inspection_item": f.inspection_item,
        "requirement": f.requirement,
        "drawing_result": f.drawing_result,
        "extracted_value": f.extracted_value,
        "evidence_text": f.evidence_text,
        "evidence_type": f.evidence_type,
        "status": f.status,
        "system_status": f.system_status,
        "explanation": f.explanation,
        "recommendation": f.recommendation,
        "severity": f.severity,
        "extraction_confidence": f.extraction_confidence,
        "compliance_confidence": f.compliance_confidence,
        "page": f.page,
        "bbox": f.bbox,
        "region_description": f.region_description,
        "rule_id": f.rule_id,
        "rule_version_id": f.rule_version_id,
        "rule_code": f.rule_code,
        "reference_doc_ids": f.reference_doc_ids or [],
        "reference_text": f.reference_text,
        "provider": f.provider,
        "reviewer_decision": f.reviewer_decision,
        "reviewer_comment": f.reviewer_comment,
        "corrected_value": f.corrected_value,
        "resolved": f.resolved,
        "status_overridden": f.status_overridden,
        "updated_at": f.updated_at.isoformat() if f.updated_at else None,
    }


def _review_counts(findings: list[models.Finding]) -> dict:
    return {
        "total": len(findings),
        "pass": sum(1 for f in findings if f.status == PASS),
        "fail": sum(1 for f in findings if f.status == FAIL),
        "double_check": sum(1 for f in findings if f.status == DOUBLE_CHECK),
        "not_checked": sum(1 for f in findings if f.status == NOT_CHECKED),
        "resolved": sum(1 for f in findings if f.resolved),
        "accepted": sum(1 for f in findings if f.reviewer_decision == "accepted"),
        "rejected": sum(1 for f in findings if f.reviewer_decision == "rejected"),
        "unverified": sum(
            1
            for f in findings
            if f.status in (FAIL, DOUBLE_CHECK) and f.reviewer_decision == "pending" and not f.resolved
        ),
    }


def _revision_dict(rev: models.ReviewRevision) -> dict:
    report_exists = bool(rev.report_path and config.from_relative(rev.report_path).exists())
    return {
        "id": rev.id,
        "review_id": rev.review_id,
        "revision_seq": rev.revision_seq,
        "drawing_revision": rev.drawing_revision,
        "drawing_id": rev.drawing_id,
        "file_name": rev.file_name,
        "review_date": rev.review_date,
        "provider": rev.provider,
        "model": rev.model,
        "ai_mode": rev.ai_mode,
        "status": rev.status,
        "counts": rev.counts or {},
        "reviewer_comments": rev.reviewer_comments,
        "final_assessment": rev.final_assessment,
        "final_decision": rev.final_decision,
        "has_report": report_exists,
        "created_at": rev.created_at.isoformat() if rev.created_at else None,
    }


def _review_summary_dict(r: models.Review) -> dict:
    findings = list(r.findings or [])
    revisions = list(r.revisions or [])
    report_exists = bool(r.report_path and config.from_relative(r.report_path).exists())
    counts = _review_counts(findings)
    return {
        "id": r.id,
        "owner_id": getattr(r, "owner_id", "local-user") or "local-user",
        "revision_seq": getattr(r, "revision_seq", 1) or 1,
        "revision_count": len(revisions) + 1,
        "drawing_id": r.drawing_id,
        "file_name": r.drawing.file_name if r.drawing else "",
        "page_count": r.drawing.page_count if r.drawing else 0,
        "product": r.product,
        "platform": r.platform,
        "part_category": r.part_category,
        "part_description": r.part_description,
        "supplier": r.supplier,
        "project": r.project,
        "drawing_number": r.drawing_number,
        "drawing_revision": r.drawing_revision,
        "review_date": r.review_date,
        "reviewer": r.reviewer,
        "provider": r.provider,
        "model": r.model,
        "ai_mode": r.ai_mode,
        "status": r.status,
        "progress": r.progress,
        "progress_message": r.progress_message,
        "error": r.error,
        "final_decision": r.final_decision,
        "report_exists": report_exists,
        "report_generated_at": r.report_generated_at.isoformat() if r.report_generated_at else None,
        "is_benchmark": r.is_benchmark,
        "unverified_count": counts["unverified"],
        "counts": counts,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "completed_at": r.completed_at.isoformat() if r.completed_at else None,
    }


def _review_full_dict(db: Session, r: models.Review) -> dict:
    base = _review_summary_dict(r)
    findings = sorted(r.findings or [], key=lambda f: f.seq)
    revisions = sorted(r.revisions or [], key=lambda rv: rv.revision_seq)
    base.update(
        {
            "drawing": {
                "id": r.drawing.id,
                "file_name": r.drawing.file_name,
                "file_size": r.drawing.file_size,
                "page_count": r.drawing.page_count,
                "page_sizes": r.drawing.page_sizes or [],
                "file_exists": config.from_relative(r.drawing.file_path).exists(),
            }
            if r.drawing
            else None,
            "selected_standard_ids": r.selected_standard_ids or [],
            "selected_reference_ids": r.selected_reference_ids or [],
            "selected_checklist_ids": r.selected_checklist_ids or [],
            "auto_include_applicable": r.auto_include_applicable,
            "run_log": r.run_log or [],
            "extraction_summary": r.extraction_summary or {},
            "retrieved_references": r.retrieved_references or [],
            "reference_comparison": r.reference_comparison or [],
            "ai_summary": r.ai_summary,
            "ai_usage": r.ai_usage or {},
            "reviewer_comments": r.reviewer_comments,
            "final_assessment": r.final_assessment,
            "expected_issues": r.expected_issues or [],
            "benchmark": review_engine.evaluate_benchmark(r) if r.expected_issues else None,
            "findings": [_finding_dict(f) for f in findings],
            "revisions": [_revision_dict(rv) for rv in revisions],
        }
    )
    return base


class ReviewCreate(BaseModel):
    drawing_id: int
    product: str = ""
    platform: str = ""
    part_category: str = ""
    part_description: str = ""
    supplier: str = ""
    project: str = ""
    drawing_number: str = ""
    drawing_revision: str = ""
    review_date: str = ""
    reviewer: str = ""
    selected_standard_ids: list[int] = []
    selected_reference_ids: list[int] = []
    selected_checklist_ids: list[int] = []
    auto_include_applicable: bool = True
    provider: str = ""
    ai_mode: str = "ai"  # ai | rules_only | test_mode
    save_options: bool = True
    is_benchmark: bool = False
    expected_issues: list[dict] = []
    auto_delete_oldest: bool = False


def _max_reviews_limit(db: Session) -> int:
    val = settings_service.get_setting(db, "general").get("max_reviews_per_user", 5)
    try:
        return max(1, int(val))
    except (TypeError, ValueError):
        return 5


def _permanently_delete_review(db: Session, review: models.Review) -> None:
    """Permanently delete a review container, its findings/revisions, reports, and unreferenced PDFs."""
    store = storage.get_storage()
    review_id = review.id
    candidate_drawing_ids: set[int] = set()
    if review.drawing_id:
        candidate_drawing_ids.add(review.drawing_id)
    for rev in review.revisions or []:
        if rev.drawing_id:
            candidate_drawing_ids.add(rev.drawing_id)
        if rev.report_path:
            store.delete_file(rev.report_path)

    if review.report_path:
        store.delete_file(review.report_path)
    ext_file = (review.extraction_summary or {}).get("extracted_file")
    if ext_file:
        store.delete_file(ext_file)

    # Also remove any extracted_data files matching review_{id}_*
    for f in config.data_path("extracted_data").glob(f"review_{review_id}_*.json"):
        try:
            f.unlink()
        except OSError:
            pass

    db.delete(review)
    db.flush()

    # Delete drawings no longer referenced by any remaining review or revision
    for did in candidate_drawing_ids:
        still_used_rev = db.query(models.Review.id).filter(models.Review.drawing_id == did).first()
        still_used_hist = db.query(models.ReviewRevision.id).filter(models.ReviewRevision.drawing_id == did).first()
        if still_used_rev or still_used_hist:
            continue
        dwg = db.get(models.Drawing, did)
        if dwg:
            store.delete_file(dwg.file_path)
            for cached in config.data_path("page_cache").glob(f"dwg_{dwg.id}_*.png"):
                try:
                    cached.unlink()
                except OSError:
                    pass
            db.delete(dwg)

    db.add(
        models.AuditLog(
            entity="review",
            entity_id=review_id,
            action="review_permanently_deleted",
            detail={"drawing_number": review.drawing_number, "removed_drawing_ids": sorted(candidate_drawing_ids)},
        )
    )
    db.commit()


def _save_metadata_options(db: Session, payload: ReviewCreate) -> None:
    if not payload.save_options:
        return
    for field in ("product", "platform", "part_category", "supplier", "project", "reviewer"):
        val = (getattr(payload, field, "") or "").strip()
        if not val:
            continue
        exists = (
            db.query(models.MetadataOption)
            .filter(models.MetadataOption.field == field, models.MetadataOption.value == val)
            .first()
        )
        if not exists:
            db.add(models.MetadataOption(field=field, value=val))


@router.get("/reviews/quota")
def get_review_quota(request: Request, owner_id: str | None = None, db: Session = Depends(database.get_db)) -> dict:
    resolved_owner = owner_id or auth_service.get_current_owner_id(request, db)
    limit = _max_reviews_limit(db)
    rows = (
        db.query(models.Review)
        .filter(models.Review.owner_id == resolved_owner)
        .order_by(models.Review.created_at.asc())
        .all()
    )
    used = len(rows)
    return {
        "owner_id": resolved_owner,
        "used": used,
        "limit": limit,
        "remaining": max(0, limit - used),
        "full": used >= limit,
        "oldest_review_id": rows[0].id if rows else None,
        "reviews": [_review_summary_dict(r) for r in reversed(rows)],
    }


@router.get("/reviews")
def list_reviews(
    request: Request,
    q: str | None = None,
    status: str | None = None,
    provider: str | None = None,
    decision: str | None = None,
    db: Session = Depends(database.get_db),
) -> list[dict]:
    owner_id = auth_service.get_current_owner_id(request, db)
    query = (
        db.query(models.Review)
        .filter(models.Review.owner_id == owner_id)
        .order_by(models.Review.created_at.desc())
    )
    if status:
        query = query.filter(models.Review.status == status)
    if provider:
        query = query.filter(models.Review.provider == provider)
    if decision:
        query = query.filter(models.Review.final_decision == decision)
    rows = query.all()
    if q:
        ql = q.lower()
        rows = [
            r
            for r in rows
            if ql in " ".join([r.drawing_number, r.project, r.product, r.platform, r.part_category, r.supplier, r.reviewer, r.drawing.file_name if r.drawing else ""]).lower()
        ]
    return [_review_summary_dict(r) for r in rows]


@router.post("/reviews")
def create_review(payload: ReviewCreate, request: Request, db: Session = Depends(database.get_db)) -> dict:
    drawing = db.get(models.Drawing, payload.drawing_id)
    if not drawing:
        raise HTTPException(status_code=404, detail="Drawing not found.")
    if payload.ai_mode not in ("ai", "rules_only", "test_mode"):
        raise HTTPException(status_code=400, detail="ai_mode must be 'ai', 'rules_only', or 'test_mode'.")

    owner_id = auth_service.get_current_owner_id(request, db)
    limit = _max_reviews_limit(db)
    existing = (
        db.query(models.Review)
        .filter(models.Review.owner_id == owner_id)
        .order_by(models.Review.created_at.asc())
        .all()
    )
    if len(existing) >= limit:
        if payload.auto_delete_oldest:
            _permanently_delete_review(db, existing[0])
        else:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "REVIEW_LIMIT_REACHED",
                    "message": (
                        f"Review container limit reached ({len(existing)}/{limit}). "
                        "Export a PDF report and permanently delete an existing review before creating a new one, "
                        "or upload a new revision into an existing review container."
                    ),
                    "used": len(existing),
                    "limit": limit,
                    "oldest_review_id": existing[0].id,
                },
            )

    default_provider = settings_service.get_setting(db, "general").get("default_provider", "gemini")
    provider = payload.provider or default_provider
    agent_row = db.get(models.AgentConfig, provider)
    review = models.Review(
        owner_id=owner_id,
        revision_seq=1,
        drawing_id=drawing.id,
        product=payload.product.strip(),
        platform=payload.platform.strip(),
        part_category=payload.part_category.strip(),
        part_description=payload.part_description.strip(),
        supplier=payload.supplier.strip(),
        project=payload.project.strip(),
        drawing_number=payload.drawing_number.strip(),
        drawing_revision=payload.drawing_revision.strip(),
        review_date=payload.review_date.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        reviewer=payload.reviewer.strip(),
        selected_standard_ids=payload.selected_standard_ids,
        selected_reference_ids=payload.selected_reference_ids,
        selected_checklist_ids=payload.selected_checklist_ids,
        auto_include_applicable=payload.auto_include_applicable,
        provider=provider,
        model=agent_row.model if agent_row else "",
        ai_mode=payload.ai_mode,
        status="draft",
        is_benchmark=payload.is_benchmark,
        expected_issues=payload.expected_issues,
    )
    db.add(review)
    _save_metadata_options(db, payload)
    db.commit()
    db.refresh(review)
    return _review_full_dict(db, review)


class StartReviewPayload(BaseModel):
    provider: str | None = None
    ai_mode: str | None = None


@router.post("/reviews/{review_id}/start")
def start_review(
    review_id: int,
    background_tasks: BackgroundTasks,
    payload: StartReviewPayload | None = None,
    sync: bool = Query(default=False),
    db: Session = Depends(database.get_db),
) -> dict:
    """Trigger the AI + deterministic drawing review workflow."""
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    if review.status == "processing":
        raise HTTPException(status_code=409, detail="Review is already processing.")
    if payload:
        if payload.provider:
            review.provider = payload.provider
            agent_row = db.get(models.AgentConfig, payload.provider)
            if agent_row:
                review.model = agent_row.model
        if payload.ai_mode:
            if payload.ai_mode not in ("ai", "rules_only", "test_mode"):
                raise HTTPException(status_code=400, detail="Invalid ai_mode.")
            review.ai_mode = payload.ai_mode
    review.status = "processing"
    review.progress = 2
    review.progress_message = "Queued for analysis..."
    review.error = ""
    db.commit()

    if sync:
        review_engine.execute_review(db, review_id)
        db.refresh(review)
        return _review_full_dict(db, review)

    background_tasks.add_task(review_engine.run_review, review_id)
    db.refresh(review)
    return _review_full_dict(db, review)


@router.get("/reviews/{review_id}")
def get_review(review_id: int, db: Session = Depends(database.get_db)) -> dict:
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    return _review_full_dict(db, review)


class ReviewUpdate(BaseModel):
    product: str | None = None
    platform: str | None = None
    part_category: str | None = None
    part_description: str | None = None
    supplier: str | None = None
    project: str | None = None
    drawing_number: str | None = None
    drawing_revision: str | None = None
    review_date: str | None = None
    reviewer: str | None = None
    reviewer_comments: str | None = None
    final_assessment: str | None = None
    final_decision: str | None = None


@router.patch("/reviews/{review_id}")
def update_review(review_id: int, payload: ReviewUpdate, db: Session = Depends(database.get_db)) -> dict:
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    data = payload.model_dump(exclude_unset=True)
    if "final_decision" in data and data["final_decision"] and data["final_decision"] not in FINAL_DECISIONS:
        raise HTTPException(status_code=400, detail=f"final_decision must be one of {FINAL_DECISIONS}")
    for k, v in data.items():
        setattr(review, k, v)
    db.commit()
    db.refresh(review)
    return _review_full_dict(db, review)


class FindingUpdate(BaseModel):
    status: str | None = None
    reviewer_decision: str | None = None  # pending | accepted | rejected
    reviewer_comment: str | None = None
    corrected_value: str | None = None
    resolved: bool | None = None


@router.patch("/reviews/{review_id}/findings/{finding_id}")
def update_finding(review_id: int, finding_id: int, payload: FindingUpdate, db: Session = Depends(database.get_db)) -> dict:
    finding = db.get(models.Finding, finding_id)
    if not finding or finding.review_id != review_id:
        raise HTTPException(status_code=404, detail="Finding not found.")
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is not None:
        if data["status"] not in STATUSES:
            raise HTTPException(status_code=400, detail=f"Status must be one of {STATUSES}")
        finding.status = data["status"]
        finding.status_overridden = finding.status != finding.system_status
    if "reviewer_decision" in data and data["reviewer_decision"] is not None:
        if data["reviewer_decision"] not in ("pending", "accepted", "rejected"):
            raise HTTPException(status_code=400, detail="reviewer_decision must be pending, accepted, or rejected.")
        finding.reviewer_decision = data["reviewer_decision"]
    if "reviewer_comment" in data and data["reviewer_comment"] is not None:
        finding.reviewer_comment = data["reviewer_comment"]
    if "corrected_value" in data and data["corrected_value"] is not None:
        finding.corrected_value = data["corrected_value"]
    if "resolved" in data and data["resolved"] is not None:
        finding.resolved = data["resolved"]
    db.commit()
    db.refresh(finding)
    return _finding_dict(finding)


class AddFindingPayload(BaseModel):
    category: str = "General"
    inspection_item: str
    requirement: str = ""
    drawing_result: str = ""
    status: str = DOUBLE_CHECK
    severity: str = "Major"
    page: int | None = 1
    reviewer_comment: str = ""


@router.post("/reviews/{review_id}/findings")
def add_manual_finding(review_id: int, payload: AddFindingPayload, db: Session = Depends(database.get_db)) -> dict:
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    if payload.status not in STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status '{payload.status}'.")
    next_seq = max((f.seq for f in review.findings), default=0) + 1
    f = models.Finding(
        review_id=review.id,
        seq=next_seq,
        run=1,
        source="manual",
        category=payload.category,
        inspection_item=payload.inspection_item,
        requirement=payload.requirement,
        drawing_result=payload.drawing_result,
        evidence_type="extracted",
        status=payload.status,
        system_status=payload.status,
        severity=payload.severity,
        page=payload.page,
        reviewer_decision="accepted",
        reviewer_comment=payload.reviewer_comment,
        provider="human",
    )
    db.add(f)
    db.commit()
    db.refresh(f)
    return _finding_dict(f)


@router.post("/reviews/{review_id}/report")
def generate_report(review_id: int, db: Session = Depends(database.get_db)) -> dict:
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    path = report_generator.generate_review_report(db, review)
    return {
        "generated": True,
        "file_name": path.name,
        "report_path": str(path),
        "download_url": f"/api/reviews/{review_id}/report",
    }


@router.get("/reviews/{review_id}/report")
def download_report(review_id: int, db: Session = Depends(database.get_db)) -> FileResponse:
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    if not review.report_path or not config.from_relative(review.report_path).exists():
        path = report_generator.generate_review_report(db, review)
    else:
        path = config.from_relative(review.report_path)
    return FileResponse(path, media_type="application/pdf", filename=path.name)


class RevisionUploadPayload(BaseModel):
    drawing_id: int
    drawing_revision: str = ""
    provider: str | None = None
    ai_mode: str | None = None
    auto_start: bool = True


@router.post("/reviews/{review_id}/revisions")
def upload_review_revision(
    review_id: int,
    payload: RevisionUploadPayload,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: Session = Depends(database.get_db),
) -> dict:
    """Link a new supplier drawing revision into an existing review container without using a new slot."""
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    if review.status == "processing":
        raise HTTPException(status_code=409, detail="Review is currently processing; wait before uploading a new revision.")
    new_drawing = db.get(models.Drawing, payload.drawing_id)
    if not new_drawing:
        raise HTTPException(status_code=404, detail="Drawing not found.")

    # Auto-generate PDF report for the current completed revision before archiving if none exists yet
    if review.status == "completed" and (
        not review.report_path or not config.from_relative(review.report_path).exists()
    ):
        report_generator.generate_review_report(db, review)
        db.refresh(review)

    # Archive current state into ReviewRevision
    cur_findings = sorted(review.findings or [], key=lambda f: f.seq)
    rev_entry = models.ReviewRevision(
        review_id=review.id,
        revision_seq=getattr(review, "revision_seq", 1) or 1,
        drawing_revision=review.drawing_revision,
        drawing_id=review.drawing_id,
        file_name=review.drawing.file_name if review.drawing else "",
        review_date=review.review_date,
        provider=review.provider,
        model=review.model,
        ai_mode=review.ai_mode,
        status=review.status,
        counts=_review_counts(cur_findings),
        findings_snapshot=[_finding_dict(f) for f in cur_findings],
        reviewer_comments=review.reviewer_comments,
        final_assessment=review.final_assessment,
        final_decision=review.final_decision,
        report_path=review.report_path,
    )
    db.add(rev_entry)

    # Point the existing review container to the new drawing revision
    review.revision_seq = (getattr(review, "revision_seq", 1) or 1) + 1
    review.drawing_id = new_drawing.id
    if payload.drawing_revision.strip():
        review.drawing_revision = payload.drawing_revision.strip()
    review.review_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    review.final_decision = ""
    review.reviewer_comments = ""
    review.final_assessment = ""
    review.report_path = ""
    review.report_generated_at = None
    review.error = ""
    if payload.provider:
        review.provider = payload.provider
        agent_row = db.get(models.AgentConfig, payload.provider)
        if agent_row:
            review.model = agent_row.model
    if payload.ai_mode:
        if payload.ai_mode not in ("ai", "rules_only", "test_mode"):
            raise HTTPException(status_code=400, detail="Invalid ai_mode.")
        review.ai_mode = payload.ai_mode

    if payload.auto_start:
        review.status = "processing"
        review.progress = 2
        review.progress_message = f"Queued revision #{review.revision_seq} for analysis..."
        db.commit()
        db.expire_all()
        if sync:
            review_engine.execute_review(db, review.id)
        else:
            background_tasks.add_task(review_engine.run_review, review.id)
    else:
        review.status = "draft"
        review.progress = 0
        review.progress_message = ""
        db.commit()

    db.refresh(review)
    return _review_full_dict(db, review)


@router.get("/reviews/{review_id}/revisions/{rev_id}/report")
def download_archived_revision_report(
    review_id: int,
    rev_id: int,
    db: Session = Depends(database.get_db),
) -> FileResponse:
    rev = db.get(models.ReviewRevision, rev_id)
    if not rev or rev.review_id != review_id:
        raise HTTPException(status_code=404, detail="Archived revision not found.")
    if not rev.report_path:
        raise HTTPException(status_code=404, detail="No PDF report was archived for this revision.")
    path = config.from_relative(rev.report_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Archived PDF report file is missing on disk.")
    return FileResponse(path, media_type="application/pdf", filename=path.name)


@router.delete("/reviews/{review_id}")
def delete_review(review_id: int, db: Session = Depends(database.get_db)) -> dict:
    review = db.get(models.Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    _permanently_delete_review(db, review)
    return {"deleted": True, "permanent": True, "id": review_id}


# ------------------------------------------------------------------ Metadata Options
@router.get("/metadata/options")
def list_metadata_options(db: Session = Depends(database.get_db)) -> dict[str, list[str]]:
    rows = db.query(models.MetadataOption).order_by(models.MetadataOption.value).all()
    grouped: dict[str, list[str]] = {
        "product": [],
        "platform": [],
        "part_category": [],
        "supplier": [],
        "project": [],
        "reviewer": [],
    }
    for r in rows:
        grouped.setdefault(r.field, []).append(r.value)
    return grouped


class OptionPayload(BaseModel):
    field: str
    value: str


@router.post("/metadata/options")
def add_metadata_option(payload: OptionPayload, db: Session = Depends(database.get_db)) -> dict:
    val = payload.value.strip()
    if not val:
        raise HTTPException(status_code=400, detail="value is required.")
    exists = (
        db.query(models.MetadataOption)
        .filter(models.MetadataOption.field == payload.field, models.MetadataOption.value == val)
        .first()
    )
    if not exists:
        db.add(models.MetadataOption(field=payload.field, value=val))
        db.commit()
    return {"field": payload.field, "value": val}
