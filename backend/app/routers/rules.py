"""Engineering Rules & Checklist management with immutable RuleVersion history."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import database, models
from ..services.rule_engine import CHECK_TYPES, FEATURE_TYPES, REQUIRED_INFO_FIELDS

router = APIRouter(prefix="/api", tags=["rules"])


class RulePayload(BaseModel):
    rule_code: str
    title: str
    category: str = "General"
    check_type: str = "numeric_range"
    description: str = ""
    applicable_products: list[str] = []
    applicable_platforms: list[str] = []
    applicable_part_categories: list[str] = []
    feature_type: str = ""
    feature_keyword: str = ""
    required_value: str = ""
    nominal: float | None = None
    tol_plus: float | None = None
    tol_minus: float | None = None
    min_value: float | None = None
    max_value: float | None = None
    allowed_values: list[str] = []
    unit: str = ""
    acceptance_criteria: str = ""
    mandatory: bool = False
    source_standard: str = ""
    source_revision: str = ""
    source_clause: str = ""
    severity: str = "Major"
    status: str = "Active"
    enabled: bool = True
    change_note: str = ""


def _serialize_version(rv: models.RuleVersion) -> dict:
    return {
        "id": rv.id,
        "version": rv.version,
        "title": rv.title,
        "category": rv.category,
        "check_type": rv.check_type,
        "description": rv.description,
        "applicable_products": rv.applicable_products or [],
        "applicable_platforms": rv.applicable_platforms or [],
        "applicable_part_categories": rv.applicable_part_categories or [],
        "feature_type": rv.feature_type,
        "feature_keyword": rv.feature_keyword,
        "required_value": rv.required_value,
        "nominal": rv.nominal,
        "tol_plus": rv.tol_plus,
        "tol_minus": rv.tol_minus,
        "min_value": rv.min_value,
        "max_value": rv.max_value,
        "allowed_values": rv.allowed_values or [],
        "unit": rv.unit,
        "acceptance_criteria": rv.acceptance_criteria,
        "mandatory": rv.mandatory,
        "source_standard": rv.source_standard,
        "source_revision": rv.source_revision,
        "source_clause": rv.source_clause,
        "severity": rv.severity,
        "status": rv.status,
        "change_note": rv.change_note,
        "created_at": rv.created_at.isoformat() if rv.created_at else None,
    }


def _serialize_rule(db: Session, r: models.Rule, include_history: bool = False) -> dict:
    rv = db.get(models.RuleVersion, r.current_version_id) if r.current_version_id else None
    base = _serialize_version(rv) if rv else {}
    out = {
        **base,
        "id": r.id,
        "rule_code": r.rule_code,
        "current_version_id": r.current_version_id,
        "enabled": r.enabled,
        "version_count": len(r.versions),
    }
    if include_history:
        out["versions"] = [_serialize_version(v) for v in reversed(r.versions)]
    return out


@router.get("/rules/meta")
def get_rule_meta() -> dict:
    return {
        "check_types": CHECK_TYPES,
        "feature_types": FEATURE_TYPES,
        "required_info_fields": REQUIRED_INFO_FIELDS,
        "severities": ["Critical", "Major", "Minor", "Info"],
        "categories": [
            "Drawing Information",
            "Dimensions",
            "Geometrical Tolerances",
            "Materials & Surface",
            "Mechanical Features",
            "Manufacturing & Assembly",
            "General",
        ],
    }


@router.get("/rules")
def list_rules(q: str | None = None, category: str | None = None, db: Session = Depends(database.get_db)) -> list[dict]:
    rules = db.query(models.Rule).filter(models.Rule.deleted == False).order_by(models.Rule.rule_code).all()  # noqa: E712
    out = [_serialize_rule(db, r) for r in rules]
    if category:
        out = [x for x in out if x.get("category") == category]
    if q:
        ql = q.lower()
        out = [
            x
            for x in out
            if ql in " ".join([x.get("rule_code", ""), x.get("title", ""), x.get("description", ""), x.get("source_standard", "")]).lower()
        ]
    return out


@router.get("/rules/{rule_id}")
def get_rule(rule_id: int, db: Session = Depends(database.get_db)) -> dict:
    r = db.get(models.Rule, rule_id)
    if not r or r.deleted:
        raise HTTPException(status_code=404, detail="Rule not found.")
    return _serialize_rule(db, r, include_history=True)


@router.post("/rules")
def create_rule(payload: RulePayload, db: Session = Depends(database.get_db)) -> dict:
    if payload.check_type not in CHECK_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid check_type '{payload.check_type}'.")
    code = payload.rule_code.strip().upper()
    if not code:
        raise HTTPException(status_code=400, detail="rule_code is required.")
    existing = db.query(models.Rule).filter(models.Rule.rule_code == code).first()
    if existing and not existing.deleted:
        raise HTTPException(status_code=409, detail=f"Rule code '{code}' already exists.")
    if existing and existing.deleted:
        # Reactivate with new version so history stays intact
        rule = existing
        rule.deleted = False
        rule.enabled = payload.enabled
        next_ver = (max(v.version for v in rule.versions) + 1) if rule.versions else 1
    else:
        rule = models.Rule(rule_code=code, enabled=payload.enabled, deleted=False)
        db.add(rule)
        db.flush()
        next_ver = 1

    data = payload.model_dump(exclude={"rule_code", "enabled"})
    rv = models.RuleVersion(rule_id=rule.id, version=next_ver, **data)
    db.add(rv)
    db.flush()
    rule.current_version_id = rv.id
    db.commit()
    db.refresh(rule)
    return _serialize_rule(db, rule, include_history=True)


@router.put("/rules/{rule_id}")
def update_rule(rule_id: int, payload: RulePayload, db: Session = Depends(database.get_db)) -> dict:
    """Create a NEW immutable RuleVersion so existing reviews retain the exact rule version used."""
    rule = db.get(models.Rule, rule_id)
    if not rule or rule.deleted:
        raise HTTPException(status_code=404, detail="Rule not found.")
    if payload.check_type not in CHECK_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid check_type '{payload.check_type}'.")

    rule.enabled = payload.enabled
    next_ver = (max(v.version for v in rule.versions) + 1) if rule.versions else 1
    data = payload.model_dump(exclude={"rule_code", "enabled"})
    rv = models.RuleVersion(rule_id=rule.id, version=next_ver, **data)
    db.add(rv)
    db.flush()
    rule.current_version_id = rv.id
    db.commit()
    db.refresh(rule)
    return _serialize_rule(db, rule, include_history=True)


@router.patch("/rules/{rule_id}/toggle")
def toggle_rule(rule_id: int, db: Session = Depends(database.get_db)) -> dict:
    rule = db.get(models.Rule, rule_id)
    if not rule or rule.deleted:
        raise HTTPException(status_code=404, detail="Rule not found.")
    rule.enabled = not rule.enabled
    db.commit()
    return _serialize_rule(db, rule)


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, db: Session = Depends(database.get_db)) -> dict:
    """Soft-delete rule so historical reviews referencing its RuleVersion stay intact."""
    rule = db.get(models.Rule, rule_id)
    if not rule or rule.deleted:
        raise HTTPException(status_code=404, detail="Rule not found.")
    rule.deleted = True
    rule.enabled = False
    db.commit()
    return {"deleted": True, "id": rule_id}


# ------------------------------------------------------------------ Checklists
class ChecklistPayload(BaseModel):
    name: str
    description: str = ""
    part_category: str = ""
    platform: str = ""
    rule_ids: list[int] = []


def _cl_dict(c: models.Checklist) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "description": c.description,
        "part_category": c.part_category,
        "platform": c.platform,
        "rule_ids": c.rule_ids or [],
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@router.get("/checklists")
def list_checklists(db: Session = Depends(database.get_db)) -> list[dict]:
    return [_cl_dict(c) for c in db.query(models.Checklist).order_by(models.Checklist.name).all()]


@router.post("/checklists")
def create_checklist(payload: ChecklistPayload, db: Session = Depends(database.get_db)) -> dict:
    c = models.Checklist(**payload.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return _cl_dict(c)


@router.put("/checklists/{checklist_id}")
def update_checklist(checklist_id: int, payload: ChecklistPayload, db: Session = Depends(database.get_db)) -> dict:
    c = db.get(models.Checklist, checklist_id)
    if not c:
        raise HTTPException(status_code=404, detail="Checklist not found.")
    for k, v in payload.model_dump().items():
        setattr(c, k, v)
    db.commit()
    db.refresh(c)
    return _cl_dict(c)


@router.delete("/checklists/{checklist_id}")
def delete_checklist(checklist_id: int, db: Session = Depends(database.get_db)) -> dict:
    c = db.get(models.Checklist, checklist_id)
    if not c:
        raise HTTPException(status_code=404, detail="Checklist not found.")
    db.delete(c)
    db.commit()
    return {"deleted": True, "id": checklist_id}
