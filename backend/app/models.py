"""SQLAlchemy ORM models for all locally stored application data."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class User(Base):
    """Authenticated user account (Google SSO / future Entra ID SSO)."""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    picture: Mapped[str] = mapped_column(String(600), default="")
    provider: Mapped[str] = mapped_column(String(30), default="google")
    provider_sub: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(30), default="engineer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentConfig(Base):
    """Non-secret AI provider configuration. API keys live in the OS credential store."""

    __tablename__ = "agent_configs"
    provider: Mapped[str] = mapped_column(String(30), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    model: Mapped[str] = mapped_column(String(200), default="")
    endpoint: Mapped[str] = mapped_column(String(500), default="")
    api_version: Mapped[str] = mapped_column(String(50), default="")
    api_style: Mapped[str] = mapped_column(String(50), default="")
    supports_vision: Mapped[bool] = mapped_column(Boolean, default=False)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    last_status: Mapped[str] = mapped_column(String(30), default="untested")
    last_error: Mapped[str] = mapped_column(Text, default="")
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MetadataOption(Base):
    """Frequently used selections (product, platform, supplier ...)."""

    __tablename__ = "metadata_options"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    field: Mapped[str] = mapped_column(String(50), index=True)
    value: Mapped[str] = mapped_column(String(300))


class Document(Base):
    """Engineering knowledge library document (standard, guideline or reference drawing)."""

    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    library: Mapped[str] = mapped_column(String(30), index=True)  # standard | reference
    doc_type: Mapped[str] = mapped_column(String(50), default="standard")
    title: Mapped[str] = mapped_column(String(300))
    doc_number: Mapped[str] = mapped_column(String(100), default="")
    revision: Mapped[str] = mapped_column(String(50), default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    product: Mapped[str] = mapped_column(String(200), default="")
    platform: Mapped[str] = mapped_column(String(200), default="")
    part_category: Mapped[str] = mapped_column(String(200), default="")
    supplier: Mapped[str] = mapped_column(String(200), default="")
    project: Mapped[str] = mapped_column(String(200), default="")
    drawing_number: Mapped[str] = mapped_column(String(100), default="")
    approval_status: Mapped[str] = mapped_column(String(50), default="")
    approval_date: Mapped[str] = mapped_column(String(30), default="")
    effective_date: Mapped[str] = mapped_column(String(30), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    file_name: Mapped[str] = mapped_column(String(300))
    file_path: Mapped[str] = mapped_column(String(600))
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    index_status: Mapped[str] = mapped_column(String(30), default="pending")
    index_error: Mapped[str] = mapped_column(Text, default="")
    extracted_features: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    chunks: Mapped[list[Chunk]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    page: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(String(300), default="")
    text: Mapped[str] = mapped_column(Text)
    document: Mapped[Document] = relationship(back_populates="chunks")


class Lesson(Base):
    """Previous engineering review finding / lesson learned."""

    __tablename__ = "lessons"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    product: Mapped[str] = mapped_column(String(200), default="")
    platform: Mapped[str] = mapped_column(String(200), default="")
    part_category: Mapped[str] = mapped_column(String(200), default="")
    supplier: Mapped[str] = mapped_column(String(200), default="")
    drawing_number: Mapped[str] = mapped_column(String(100), default="")
    original_issue: Mapped[str] = mapped_column(Text, default="")
    problem_description: Mapped[str] = mapped_column(Text, default="")
    root_cause: Mapped[str] = mapped_column(Text, default="")
    supplier_correction: Mapped[str] = mapped_column(Text, default="")
    final_decision: Mapped[str] = mapped_column(Text, default="")
    lessons_learned: Mapped[str] = mapped_column(Text, default="")
    source_review_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Rule(Base):
    """Engineering rule identity. Content lives in immutable RuleVersion rows."""

    __tablename__ = "rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    current_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    versions: Mapped[list[RuleVersion]] = relationship(
        back_populates="rule", order_by="RuleVersion.version", foreign_keys="RuleVersion.rule_id"
    )


class RuleVersion(Base):
    __tablename__ = "rule_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("rules.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(100), default="General")
    check_type: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(Text, default="")
    applicable_products: Mapped[list] = mapped_column(JSON, default=list)
    applicable_platforms: Mapped[list] = mapped_column(JSON, default=list)
    applicable_part_categories: Mapped[list] = mapped_column(JSON, default=list)
    feature_type: Mapped[str] = mapped_column(String(50), default="")
    feature_keyword: Mapped[str] = mapped_column(String(200), default="")
    required_value: Mapped[str] = mapped_column(String(300), default="")
    nominal: Mapped[float | None] = mapped_column(Float, nullable=True)
    tol_plus: Mapped[float | None] = mapped_column(Float, nullable=True)
    tol_minus: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    allowed_values: Mapped[list] = mapped_column(JSON, default=list)
    unit: Mapped[str] = mapped_column(String(20), default="")
    acceptance_criteria: Mapped[str] = mapped_column(Text, default="")
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    source_standard: Mapped[str] = mapped_column(String(300), default="")
    source_revision: Mapped[str] = mapped_column(String(50), default="")
    source_clause: Mapped[str] = mapped_column(String(100), default="")
    severity: Mapped[str] = mapped_column(String(20), default="Major")
    status: Mapped[str] = mapped_column(String(20), default="Active")
    change_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    rule: Mapped[Rule] = relationship(back_populates="versions", foreign_keys=[rule_id])


class Checklist(Base):
    __tablename__ = "checklists"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    part_category: Mapped[str] = mapped_column(String(200), default="")
    platform: Mapped[str] = mapped_column(String(200), default="")
    rule_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Drawing(Base):
    """Uploaded supplier drawing (original PDF is the source of truth)."""

    __tablename__ = "drawings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_name: Mapped[str] = mapped_column(String(300))
    file_path: Mapped[str] = mapped_column(String(600))
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    page_sizes: Mapped[list] = mapped_column(JSON, default=list)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(100), default="local-user", index=True)
    revision_seq: Mapped[int] = mapped_column(Integer, default=1)
    drawing_id: Mapped[int | None] = mapped_column(ForeignKey("drawings.id", ondelete="SET NULL"), nullable=True)
    # drawing information
    product: Mapped[str] = mapped_column(String(200), default="")
    platform: Mapped[str] = mapped_column(String(200), default="")
    part_category: Mapped[str] = mapped_column(String(200), default="")
    part_description: Mapped[str] = mapped_column(Text, default="")
    supplier: Mapped[str] = mapped_column(String(200), default="")
    project: Mapped[str] = mapped_column(String(200), default="")
    drawing_number: Mapped[str] = mapped_column(String(100), default="")
    drawing_revision: Mapped[str] = mapped_column(String(50), default="")
    review_date: Mapped[str] = mapped_column(String(30), default="")
    reviewer: Mapped[str] = mapped_column(String(200), default="")
    # selections
    selected_standard_ids: Mapped[list] = mapped_column(JSON, default=list)
    selected_reference_ids: Mapped[list] = mapped_column(JSON, default=list)
    selected_checklist_ids: Mapped[list] = mapped_column(JSON, default=list)
    auto_include_applicable: Mapped[bool] = mapped_column(Boolean, default=True)
    # AI agent
    provider: Mapped[str] = mapped_column(String(30), default="")
    model: Mapped[str] = mapped_column(String(200), default="")
    ai_mode: Mapped[str] = mapped_column(String(30), default="ai")  # ai | rules_only
    # processing
    status: Mapped[str] = mapped_column(String(30), default="draft")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    progress_message: Mapped[str] = mapped_column(String(300), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    run_log: Mapped[list] = mapped_column(JSON, default=list)
    extraction_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    retrieved_references: Mapped[list] = mapped_column(JSON, default=list)
    reference_comparison: Mapped[list] = mapped_column(JSON, default=list)
    ai_summary: Mapped[str] = mapped_column(Text, default="")
    ai_raw: Mapped[dict] = mapped_column(JSON, default=dict)
    ai_usage: Mapped[dict] = mapped_column(JSON, default=dict)
    # human decision
    reviewer_comments: Mapped[str] = mapped_column(Text, default="")
    final_assessment: Mapped[str] = mapped_column(Text, default="")
    final_decision: Mapped[str] = mapped_column(String(50), default="")
    report_path: Mapped[str] = mapped_column(String(600), default="")
    report_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_benchmark: Mapped[bool] = mapped_column(Boolean, default=False)
    expected_issues: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    drawing: Mapped[Drawing | None] = relationship()
    findings: Mapped[list[Finding]] = relationship(
        back_populates="review", cascade="all, delete-orphan", order_by="Finding.seq"
    )
    revisions: Mapped[list[ReviewRevision]] = relationship(
        back_populates="review", cascade="all, delete-orphan", order_by="ReviewRevision.revision_seq"
    )


class ReviewRevision(Base):
    """Archived revision snapshot inside a Review container (linked revisions)."""

    __tablename__ = "review_revisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), index=True)
    revision_seq: Mapped[int] = mapped_column(Integer)
    drawing_revision: Mapped[str] = mapped_column(String(50), default="")
    drawing_id: Mapped[int | None] = mapped_column(ForeignKey("drawings.id", ondelete="SET NULL"), nullable=True)
    file_name: Mapped[str] = mapped_column(String(300), default="")
    review_date: Mapped[str] = mapped_column(String(30), default="")
    provider: Mapped[str] = mapped_column(String(30), default="")
    model: Mapped[str] = mapped_column(String(200), default="")
    ai_mode: Mapped[str] = mapped_column(String(30), default="ai")
    status: Mapped[str] = mapped_column(String(30), default="completed")
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    findings_snapshot: Mapped[list] = mapped_column(JSON, default=list)
    reviewer_comments: Mapped[str] = mapped_column(Text, default="")
    final_assessment: Mapped[str] = mapped_column(Text, default="")
    final_decision: Mapped[str] = mapped_column(String(50), default="")
    report_path: Mapped[str] = mapped_column(String(600), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    review: Mapped[Review] = relationship(back_populates="revisions")


class Finding(Base):
    __tablename__ = "findings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    run: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(30))  # rule | ai | extraction | reference
    category: Mapped[str] = mapped_column(String(100), default="")
    inspection_item: Mapped[str] = mapped_column(String(300))
    requirement: Mapped[str] = mapped_column(Text, default="")
    drawing_result: Mapped[str] = mapped_column(Text, default="")
    extracted_value: Mapped[str] = mapped_column(String(200), default="")
    evidence_text: Mapped[str] = mapped_column(Text, default="")
    evidence_type: Mapped[str] = mapped_column(String(30), default="")  # extracted | interpreted | none
    status: Mapped[str] = mapped_column(String(20))
    system_status: Mapped[str] = mapped_column(String(20))
    explanation: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(20), default="")
    extraction_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    compliance_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bbox: Mapped[list | None] = mapped_column(JSON, nullable=True)  # normalized [x0,y0,x1,y1]
    region_description: Mapped[str] = mapped_column(String(300), default="")
    rule_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rule_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rule_code: Mapped[str] = mapped_column(String(50), default="")
    reference_doc_ids: Mapped[list] = mapped_column(JSON, default=list)
    reference_text: Mapped[str] = mapped_column(Text, default="")
    provider: Mapped[str] = mapped_column(String(30), default="")
    # reviewer verification
    reviewer_decision: Mapped[str] = mapped_column(String(20), default="pending")  # pending|accepted|rejected
    reviewer_comment: Mapped[str] = mapped_column(Text, default="")
    corrected_value: Mapped[str] = mapped_column(String(200), default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    status_overridden: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    review: Mapped[Review] = relationship(back_populates="findings")


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(100))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
