"""Database models for the approval package review platform."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30), default="student")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    created_tasks: Mapped[list["ApprovalTask"]] = relationship(back_populates="owner")
    submissions: Mapped[list["Submission"]] = relationship(back_populates="student")


class ApprovalTask(Base):
    __tablename__ = "approval_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(100), default="general")
    status: Mapped[str] = mapped_column(String(50), default="draft")
    start_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    end_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    output_format: Mapped[str] = mapped_column(String(80), default="review_report")
    ai_features: Mapped[dict] = mapped_column(JSON, default=dict)
    review_policy: Mapped[dict] = mapped_column(JSON, default=dict)
    creation_source: Mapped[str] = mapped_column(String(40), default="custom")
    scene_template_version_id: Mapped[int | None] = mapped_column(ForeignKey("scene_template_versions.id"), nullable=True)
    copied_from_task_id: Mapped[int | None] = mapped_column(ForeignKey("approval_tasks.id"), nullable=True)
    parameter_values: Mapped[dict] = mapped_column(JSON, default=dict)
    current_task_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    owner: Mapped[User | None] = relationship(back_populates="created_tasks")
    fields: Mapped[list["TaskField"]] = relationship(back_populates="task", cascade="all, delete-orphan")
    rules: Mapped[list["TaskRule"]] = relationship(back_populates="task", cascade="all, delete-orphan")
    materials: Mapped[list["MaterialRequirement"]] = relationship(back_populates="task", cascade="all, delete-orphan")
    templates: Mapped[list["TemplateLibraryItem"]] = relationship(back_populates="task", cascade="all, delete-orphan")
    assets: Mapped[list["TaskAsset"]] = relationship(back_populates="task", cascade="all, delete-orphan")
    submissions: Mapped[list["Submission"]] = relationship(back_populates="task", cascade="all, delete-orphan")


class SceneTemplate(Base):
    __tablename__ = "scene_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default="")
    scene_key: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    scope: Mapped[str] = mapped_column(String(60), default="system_builtin")
    status: Mapped[str] = mapped_column(String(40), default="active")
    category: Mapped[str] = mapped_column(String(100), default="general")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    versions: Mapped[list["SceneTemplateVersion"]] = relationship(back_populates="scene_template", cascade="all, delete-orphan")


class SceneTemplateVersion(Base):
    __tablename__ = "scene_template_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    scene_template_id: Mapped[int] = mapped_column(ForeignKey("scene_templates.id"), index=True)
    display_name: Mapped[str] = mapped_column(String(220))
    academic_year_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    internal_revision_no: Mapped[int] = mapped_column(Integer, default=1)
    specification_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    parameter_schema: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    effective_from: Mapped[str | None] = mapped_column(String(40), nullable=True)
    effective_to: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    scene_template: Mapped[SceneTemplate] = relationship(back_populates="versions")


class TaskVersion(Base):
    __tablename__ = "task_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("approval_tasks.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    published_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class TaskField(Base):
    __tablename__ = "task_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("approval_tasks.id"), index=True)
    field_key: Mapped[str] = mapped_column(String(120))
    label: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    data_type: Mapped[str] = mapped_column(String(40), default="text")
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    source_material: Mapped[str] = mapped_column(String(120), default="")
    allow_ai_suggestion: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    task: Mapped[ApprovalTask] = relationship(back_populates="fields")


class TaskRule(Base):
    __tablename__ = "task_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("approval_tasks.id"), index=True)
    name: Mapped[str] = mapped_column(String(180))
    rule_type: Mapped[str] = mapped_column(String(80))
    field_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    severity: Mapped[str] = mapped_column(String(40), default="medium")
    message: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(40), default="custom")
    applicant_visible: Mapped[bool] = mapped_column(Boolean, default=True)
    applicant_message: Mapped[str] = mapped_column(Text, default="")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)
    decision: Mapped[str] = mapped_column(String(40), default="active")

    task: Mapped[ApprovalTask] = relationship(back_populates="rules")


class MaterialRequirement(Base):
    __tablename__ = "attachment_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("approval_tasks.id"), index=True)
    name: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default="")
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    accepted_types: Mapped[list] = mapped_column(JSON, default=list)
    min_count: Mapped[int] = mapped_column(Integer, default=1)
    max_count: Mapped[int] = mapped_column(Integer, default=1)
    requires_template: Mapped[bool] = mapped_column(Boolean, default=False)
    missing_message: Mapped[str] = mapped_column(Text, default="")

    task: Mapped[ApprovalTask] = relationship(back_populates="materials")


class TemplateLibraryItem(Base):
    __tablename__ = "template_library_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("approval_tasks.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(180))
    template_type: Mapped[str] = mapped_column(String(80), default="application_form")
    file_type: Mapped[str] = mapped_column(String(40), default="docx")
    source: Mapped[str] = mapped_column(String(80), default="uploaded_by_admin")
    version: Mapped[str] = mapped_column(String(60), default="v1")
    description: Mapped[str] = mapped_column(Text, default="")
    fields: Mapped[list] = mapped_column(JSON, default=list)
    related_rules: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(50), default="draft")
    download_url: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    task: Mapped[ApprovalTask | None] = relationship(back_populates="templates")


class TaskAsset(Base):
    __tablename__ = "task_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("approval_tasks.id"), nullable=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    asset_type: Mapped[str] = mapped_column(String(60), default="template")
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(40), default="")
    content_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    storage_path: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    task: Mapped[ApprovalTask | None] = relationship(back_populates="assets")


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("approval_tasks.id"), index=True)
    task_version_id: Mapped[int | None] = mapped_column(ForeignKey("task_versions.id"), nullable=True, index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(60), default="submitted")
    current_round: Mapped[int] = mapped_column(Integer, default=1)
    form_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    files: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    task: Mapped[ApprovalTask] = relationship(back_populates="submissions")
    student: Mapped[User | None] = relationship(back_populates="submissions")
    review_results: Mapped[list["ReviewResult"]] = relationship(back_populates="submission", cascade="all, delete-orphan")
    revision_rounds: Mapped[list["RevisionRound"]] = relationship(back_populates="submission", cascade="all, delete-orphan")
    admin_reviews: Mapped[list["AdminReview"]] = relationship(back_populates="submission", cascade="all, delete-orphan")
    versions: Mapped[list["SubmissionVersion"]] = relationship(back_populates="submission", cascade="all, delete-orphan")
    findings: Mapped[list["ReviewFinding"]] = relationship(back_populates="submission", cascade="all, delete-orphan")


class SubmissionVersion(Base):
    __tablename__ = "submission_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(60), default="submitted")
    form_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    files: Mapped[list] = mapped_column(JSON, default=list)
    change_summary: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    submission: Mapped[Submission] = relationship(back_populates="versions")


class RevisionRound(Base):
    __tablename__ = "revision_rounds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    round_no: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(60), default="need_revision")
    findings: Mapped[list] = mapped_column(JSON, default=list)
    suggestions: Mapped[list] = mapped_column(JSON, default=list)
    fixed_items: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    submission: Mapped[Submission] = relationship(back_populates="revision_rounds")


class ReviewResult(Base):
    __tablename__ = "review_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("submission_versions.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(60), default="need_revision")
    risk_level: Mapped[str] = mapped_column(String(40), default="medium")
    route: Mapped[str] = mapped_column(String(80), default="manual_review")
    extracted_fields: Mapped[dict] = mapped_column(JSON, default=dict)
    missing_fields: Mapped[list] = mapped_column(JSON, default=list)
    missing_materials: Mapped[list] = mapped_column(JSON, default=list)
    inconsistent_fields: Mapped[list] = mapped_column(JSON, default=list)
    template_errors: Mapped[list] = mapped_column(JSON, default=list)
    risk_items: Mapped[list] = mapped_column(JSON, default=list)
    suggestions: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    submission: Mapped[Submission] = relationship(back_populates="review_results")
    findings: Mapped[list["ReviewFinding"]] = relationship(back_populates="review_result", cascade="all, delete-orphan")


class ReviewFinding(Base):
    __tablename__ = "review_findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    review_result_id: Mapped[int | None] = mapped_column(ForeignKey("review_results.id"), nullable=True, index=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("submission_versions.id"), nullable=True, index=True)
    finding_type: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    file_name: Mapped[str] = mapped_column(String(255), default="")
    asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    field_key: Mapped[str] = mapped_column(String(120), default="")
    rule_basis: Mapped[str] = mapped_column(Text, default="")
    evidence_text: Mapped[str] = mapped_column(Text, default="")
    risk_level: Mapped[str] = mapped_column(String(40), default="medium")
    suggestion: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default="open")
    human_action: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    review_result: Mapped[ReviewResult | None] = relationship(back_populates="findings")
    submission: Mapped[Submission] = relationship(back_populates="findings")
    version: Mapped[SubmissionVersion | None] = relationship()


class AdminReview(Base):
    __tablename__ = "admin_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("submission_versions.id"), nullable=True, index=True)
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision: Mapped[str] = mapped_column(String(60))
    comment: Mapped[str] = mapped_column(Text, default="")
    ai_status: Mapped[str] = mapped_column(String(60), default="")
    ai_risk_level: Mapped[str] = mapped_column(String(40), default="")
    ai_confidence: Mapped[int] = mapped_column(Integer, default=0)
    final_decision: Mapped[str] = mapped_column(String(60), default="")
    previous_status: Mapped[str] = mapped_column(String(60), default="")
    new_status: Mapped[str] = mapped_column(String(60), default="")
    modified_findings: Mapped[list] = mapped_column(JSON, default=list)
    ai_human_consistent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    submission: Mapped[Submission] = relationship(back_populates="admin_reviews")


class OperationLog(Base):
    __tablename__ = "operation_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(120))
    target_type: Mapped[str] = mapped_column(String(80))
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
