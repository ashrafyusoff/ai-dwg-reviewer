"""Dashboard metrics, charts, and recent activity."""
from __future__ import annotations

from collections import Counter, defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import database, models
from ..services.rule_engine import DOUBLE_CHECK, FAIL, NOT_CHECKED, PASS

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def get_dashboard(db: Session = Depends(database.get_db)) -> dict:
    reviews = db.query(models.Review).order_by(models.Review.created_at.desc()).all()
    findings = db.query(models.Finding).order_by(models.Finding.updated_at.desc()).all()

    total_reviews = len(reviews)
    completed = sum(1 for r in reviews if r.status == "completed")
    failed_reviews = sum(1 for r in reviews if r.status == "failed")
    in_progress = sum(1 for r in reviews if r.status in ("draft", "processing"))

    # Group findings by review_id
    by_review: dict[int, list[models.Finding]] = defaultdict(list)
    for f in findings:
        by_review[f.review_id].append(f)

    requiring_attention = 0
    pending_verification = 0
    for r in reviews:
        if r.status != "completed":
            continue
        rfs = by_review.get(r.id, [])
        if any(f.status in (FAIL, DOUBLE_CHECK) and not f.resolved for f in rfs):
            requiring_attention += 1
        if not r.final_decision or r.final_decision == "Pending further verification" or any(
            f.reviewer_decision == "pending" and f.status in (FAIL, DOUBLE_CHECK) for f in rfs
        ):
            pending_verification += 1

    # Status distribution across all findings
    f_counts = Counter(f.status for f in findings)
    status_distribution = [
        {"status": "PASS", "label": "Pass", "count": f_counts.get(PASS, 0)},
        {"status": "FAIL", "label": "Fail", "count": f_counts.get(FAIL, 0)},
        {"status": "DOUBLE_CHECK", "label": "Double-Check", "count": f_counts.get(DOUBLE_CHECK, 0)},
        {"status": "NOT_CHECKED", "label": "Not Checked", "count": f_counts.get(NOT_CHECKED, 0)},
    ]

    # Review history over time (by YYYY-MM-DD)
    by_day: dict[str, dict] = {}
    for r in sorted(reviews, key=lambda x: x.created_at):
        day = r.review_date or (r.created_at.strftime("%Y-%m-%d") if r.created_at else "Unknown")
        if day not in by_day:
            by_day[day] = {"date": day, "total": 0, "completed": 0, "failed": 0}
        by_day[day]["total"] += 1
        if r.status == "completed":
            by_day[day]["completed"] += 1
        elif r.status == "failed":
            by_day[day]["failed"] += 1
    history_over_time = list(by_day.values())[-14:]

    # Common supplier drawing issues (FAIL or DOUBLE_CHECK grouped by category)
    issue_counts = Counter(
        (f.category or "General")
        for f in findings
        if f.status in (FAIL, DOUBLE_CHECK) and f.reviewer_decision != "rejected"
    )
    common_issues = [{"category": k, "count": v} for k, v in issue_counts.most_common(8)]

    # Recent reviews
    recent_reviews = []
    for r in reviews[:8]:
        rfs = by_review.get(r.id, [])
        recent_reviews.append(
            {
                "id": r.id,
                "drawing_number": r.drawing_number or (r.drawing.file_name if r.drawing else f"Review #{r.id}"),
                "drawing_revision": r.drawing_revision,
                "part_category": r.part_category,
                "supplier": r.supplier,
                "project": r.project,
                "provider": r.provider,
                "model": r.model,
                "ai_mode": r.ai_mode,
                "status": r.status,
                "final_decision": r.final_decision,
                "review_date": r.review_date or (r.created_at.strftime("%Y-%m-%d") if r.created_at else ""),
                "counts": {
                    "total": len(rfs),
                    "pass": sum(1 for f in rfs if f.status == PASS),
                    "fail": sum(1 for f in rfs if f.status == FAIL),
                    "double_check": sum(1 for f in rfs if f.status == DOUBLE_CHECK),
                    "not_checked": sum(1 for f in rfs if f.status == NOT_CHECKED),
                },
            }
        )

    # Recent critical / attention findings
    review_map = {r.id: r for r in reviews}
    recent_findings = []
    for f in findings:
        if f.status not in (FAIL, DOUBLE_CHECK):
            continue
        r = review_map.get(f.review_id)
        recent_findings.append(
            {
                "id": f.id,
                "review_id": f.review_id,
                "drawing_number": (r.drawing_number if r else "") or f"Review #{f.review_id}",
                "inspection_item": f.inspection_item,
                "category": f.category,
                "status": f.status,
                "severity": f.severity,
                "drawing_result": f.drawing_result,
                "resolved": f.resolved,
            }
        )
        if len(recent_findings) >= 10:
            break

    # Library summary
    std_count = db.query(models.Document).filter(models.Document.library == "standard").count()
    ref_count = db.query(models.Document).filter(models.Document.library == "reference").count()
    rule_count = db.query(models.Rule).filter(models.Rule.deleted == False, models.Rule.enabled == True).count()  # noqa: E712
    lesson_count = db.query(models.Lesson).count()

    return {
        "kpis": {
            "total_reviews": total_reviews,
            "completed_reviews": completed,
            "requiring_attention": requiring_attention,
            "failed_reviews": failed_reviews,
            "pending_verification": pending_verification,
            "in_progress": in_progress,
        },
        "library_counts": {
            "standards": std_count,
            "references": ref_count,
            "active_rules": rule_count,
            "lessons": lesson_count,
        },
        "status_distribution": status_distribution,
        "history_over_time": history_over_time,
        "common_issues": common_issues,
        "recent_reviews": recent_reviews,
        "recent_findings": recent_findings,
    }
