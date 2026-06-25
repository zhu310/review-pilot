"""Database-backed APIs for approval task configuration and package review."""

import base64
import hmac
import json
import secrets
import time
from hashlib import sha256
from pathlib import Path
import re
from typing import Any, List
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import desc, inspect, text
from sqlalchemy.orm import Session, object_session, selectinload

from app.config import settings
from app.db.session import get_db
from app.services.document_parser import parse_document
from app.services.evaluation import build_evaluation_report
from app.services.llm_audit import semantic_audit
from app.services.task_lifecycle import (
    applicant_requirements_from_snapshot,
    check_task_publish_ready,
    copy_task_from_history,
    create_custom_task,
    create_task_from_scene,
    publish_task,
    seed_builtin_scene_templates,
    task_snapshot,
)
from app.models import (
    AdminReview,
    ApprovalTask,
    MaterialRequirement,
    OperationLog,
    ReviewFinding,
    ReviewResult,
    RevisionRound,
    SceneTemplate,
    SceneTemplateVersion,
    Submission,
    SubmissionVersion,
    TaskAsset,
    TaskField,
    TaskRule,
    TaskVersion,
    TemplateLibraryItem,
    User,
)
from app.schemas import (
    AdminReviewRequest,
    AdminReviewResponse,
    AuthResponse,
    DashboardMetric,
    DashboardResponse,
    ApplicantTaskRequirementsResponse,
    CopyTaskRequest,
    CreateFromSceneRequest,
    EvidenceItem,
    LoginRequest,
    MaterialRequirementPayload,
    RegisterRequest,
    ReviewResponse,
    ReviewFindingResponse,
    RevisionRoundResponse,
    RuleDraftRequest,
    RuleDraftResponse,
    PublishCheckResponse,
    SceneTemplateResponse,
    SceneTemplateVersionResponse,
    SubmissionArchiveItem,
    SubmissionCreateRequest,
    SubmissionDossierResponse,
    SubmissionResponse,
    SubmissionVersionArchive,
    SubmissionVersionResponse,
    TaskCreateRequest,
    TaskAssetResponse,
    TaskFieldPayload,
    TaskFieldUpdatePayload,
    TaskResponse,
    TaskRulePayload,
    TaskRuleUpdatePayload,
    TaskUpdateRequest,
    TaskVersionResponse,
    TemplateDraftRequest,
    TemplateDraftResponse,
    TemplateLibraryItemPayload,
    TemplateLibraryItemResponse,
    UserProfile,
)

router = APIRouter(tags=["platform"])
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads" / "task-assets"
TOKEN_TTL_SECONDS = 60 * 60 * 8
_DEV_AUTH_SECRET = secrets.token_urlsafe(32)


def ensure_database_schema(engine) -> None:
    """Patch columns added during rapid local development.

    SQLAlchemy create_all creates missing tables but intentionally does not alter
    existing tables. This helper keeps the developer database usable without a
    full migration tool while the schema is still evolving.
    """
    inspector = inspect(engine)
    dialect = engine.dialect.name

    def column_type(kind: str) -> str:
        if kind == "json":
            return "JSON" if dialect != "postgresql" else "JSON"
        if kind == "bool":
            return "BOOLEAN"
        if kind == "int":
            return "INTEGER"
        if kind == "text":
            return "TEXT"
        return kind

    def default_expr(kind: str, default: str | None) -> str:
        if default is None:
            return ""
        if kind == "json" and dialect == "postgresql":
            return f" DEFAULT '{default}'::json"
        if kind == "json":
            return f" DEFAULT '{default}'"
        return f" DEFAULT {default}"

    def add_column(table: str, column: str, kind: str, default: str | None = None):
        if table not in inspector.get_table_names():
            return
        existing = {item["name"] for item in inspector.get_columns(table)}
        if column in existing:
            return
        sql = f"ALTER TABLE {table} ADD COLUMN {column} {column_type(kind)}{default_expr(kind, default)}"
        with engine.begin() as conn:
            conn.execute(text(sql))

    add_column("approval_tasks", "review_policy", "json", "{}")
    add_column("approval_tasks", "creation_source", "VARCHAR(40)", "'custom'")
    add_column("approval_tasks", "scene_template_version_id", "int", None)
    add_column("approval_tasks", "copied_from_task_id", "int", None)
    add_column("approval_tasks", "parameter_values", "json", "{}")
    add_column("approval_tasks", "current_task_version_id", "int", None)
    add_column("task_rules", "source", "VARCHAR(40)", "'custom'")
    add_column("task_rules", "applicant_visible", "bool", "true")
    add_column("task_rules", "applicant_message", "text", "''")
    add_column("task_rules", "confirmed", "bool", "true")
    add_column("task_rules", "decision", "VARCHAR(40)", "'active'")
    add_column("submissions", "current_round", "int", "1")
    add_column("submissions", "task_version_id", "int", None)
    add_column("review_results", "version_id", "int", None)
    add_column("review_results", "risk_level", "VARCHAR(40)", "'medium'")
    add_column("review_results", "route", "VARCHAR(80)", "'manual_review'")
    add_column("review_results", "template_errors", "json", "[]")
    add_column("attachment_requirements", "missing_message", "text", "''")
    add_column("attachment_requirements", "min_count", "int", "1")
    add_column("attachment_requirements", "max_count", "int", "1")
    add_column("attachment_requirements", "requires_template", "bool", "false")
    add_column("task_assets", "owner_id", "int", None)
    add_column("admin_reviews", "version_id", "int", None)
    add_column("admin_reviews", "ai_status", "VARCHAR(60)", "''")
    add_column("admin_reviews", "ai_risk_level", "VARCHAR(40)", "''")
    add_column("admin_reviews", "ai_confidence", "int", "0")
    add_column("admin_reviews", "final_decision", "VARCHAR(60)", "''")
    add_column("admin_reviews", "previous_status", "VARCHAR(60)", "''")
    add_column("admin_reviews", "new_status", "VARCHAR(60)", "''")
    add_column("admin_reviews", "modified_findings", "json", "[]")
    add_column("admin_reviews", "ai_human_consistent", "bool", "false")


def _hash_password(password: str) -> str:
    return sha256(password.encode()).hexdigest()


def _auth_secret() -> bytes:
    return (settings.AUTH_TOKEN_SECRET or _DEV_AUTH_SECRET).encode("utf-8")


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _make_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
        "nonce": secrets.token_urlsafe(12),
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8"))
    signature = _b64encode(hmac.new(_auth_secret(), body.encode("ascii"), "sha256").digest())
    return f"campus-token.{body}.{signature}"


def _token_user_id(token: str) -> int:
    try:
        prefix, body, signature = token.split(".", 2)
        if prefix != "campus-token":
            raise ValueError("bad prefix")
        expected = _b64encode(hmac.new(_auth_secret(), body.encode("ascii"), "sha256").digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("bad signature")
        payload = json.loads(_b64decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("expired")
        raw_user_id = str(payload.get("sub", ""))
        if not raw_user_id.isdigit():
            raise ValueError("bad subject")
        return int(raw_user_id)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="invalid authentication token") from exc


def _user_profile(user: User) -> UserProfile:
    return UserProfile(id=user.id, name=user.name, email=user.email, role=user.role)


def _current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization:
        raise HTTPException(status_code=401, detail="authentication required")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="invalid authentication token")
    user = db.query(User).filter(User.id == _token_user_id(token)).first()
    if not user:
        raise HTTPException(status_code=401, detail="invalid authentication token")
    return user


def _current_admin(user: User = Depends(_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="admin permission required")
    return user


TERMINAL_SUBMISSION_STATUSES = {"approved", "rejected", "auto_approved", "archived"}
REVIEW_RUN_SOURCE_STATUSES = {"submitted", "resubmitted"}
MANUAL_REVIEW_ACTIONABLE_STATUSES = {"ready_for_review"}
SUBMISSION_STATUS_TRANSITIONS = {
    "submitted": {"ai_reviewing"},
    "ai_reviewing": {"need_revision", "ready_for_review", "auto_approved"},
    "need_revision": {"resubmitted"},
    "resubmitted": {"ai_reviewing"},
    "ready_for_review": {"approved", "rejected", "need_revision"},
}
TASK_STATUSES = {"draft", "published", "closed", "archived"}


def _ensure_can_access_submission(user: User, submission: Submission) -> None:
    if user.role == "admin":
        return
    if submission.student_id != user.id:
        raise HTTPException(status_code=403, detail="cannot access another user's submission")


def _transition_submission_status(
    db: Session,
    submission: Submission,
    new_status: str,
    transition_source: str,
    actor_id: int | None,
    reason: str,
    version: SubmissionVersion | None = None,
) -> None:
    previous_status = submission.status
    if previous_status == new_status:
        return
    allowed = SUBMISSION_STATUS_TRANSITIONS.get(previous_status, set())
    if new_status not in allowed:
        raise HTTPException(status_code=409, detail=f"illegal status transition {previous_status} -> {new_status}")
    submission.status = new_status
    if version:
        version.status = new_status
    db.add(
        OperationLog(
            actor_id=actor_id,
            action="submission_status_transition",
            target_type="submission",
            target_id=submission.id,
            payload={
                "previous_status": previous_status,
                "new_status": new_status,
                "transition_source": transition_source,
                "actor_id": actor_id,
                "timestamp": int(time.time()),
                "reason": reason,
                "version_id": version.id if version else None,
            },
        )
    )


def _commit_or_rollback(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def _field_payload(field: TaskField) -> TaskFieldPayload:
    return TaskFieldPayload(
        id=field.id,
        field_key=field.field_key,
        label=field.label,
        description=field.description,
        data_type=field.data_type,
        required=field.required,
        source_material=field.source_material,
        allow_ai_suggestion=field.allow_ai_suggestion,
    )


def _rule_payload(rule: TaskRule) -> TaskRulePayload:
    return TaskRulePayload(
        id=rule.id,
        name=rule.name,
        rule_type=rule.rule_type,
        field_key=rule.field_key,
        config=rule.config or {},
        severity=rule.severity,
        message=rule.message,
        enabled=rule.enabled,
        source=rule.source,
        applicant_visible=rule.applicant_visible,
        applicant_message=rule.applicant_message,
        confirmed=rule.confirmed,
        decision=rule.decision or "active",
    )


def _material_payload(material: MaterialRequirement):
    return {
        "id": material.id,
        "name": material.name,
        "description": material.description,
        "required": material.required,
        "accepted_types": material.accepted_types or [],
        "min_count": material.min_count,
        "max_count": material.max_count,
        "requires_template": material.requires_template,
        "missing_message": material.missing_message,
    }


def _template_payload(template: TemplateLibraryItem) -> TemplateLibraryItemPayload:
    return TemplateLibraryItemPayload(
        name=template.name,
        template_type=template.template_type,
        file_type=template.file_type,
        source=template.source,
        version=template.version,
        description=template.description,
        fields=template.fields or [],
        related_rules=template.related_rules or [],
        status=template.status,
        download_url=template.download_url,
    )


def _template_response(template: TemplateLibraryItem) -> TemplateLibraryItemResponse:
    return TemplateLibraryItemResponse(id=template.id, task_id=template.task_id, **_template_payload(template).model_dump())


def _asset_response(asset: TaskAsset) -> TaskAssetResponse:
    return TaskAssetResponse(
        id=asset.id,
        task_id=asset.task_id,
        asset_type=asset.asset_type,
        original_name=asset.original_name,
        file_type=asset.file_type,
        content_type=asset.content_type,
        size=asset.size,
        description=asset.description,
        download_url=f"/api/assets/{asset.id}/download",
    )


def _extract_asset_id(download_url: str | None) -> int | None:
    if not download_url:
        return None
    match = re.search(r"/assets/(\d+)/download", download_url)
    return int(match.group(1)) if match else None


def _task_response(task: ApprovalTask) -> TaskResponse:
    task_submissions = _latest_submission_per_student_task(list(task.submissions))
    db = object_session(task)
    published_at = None
    if task.current_task_version_id and db:
        version = db.query(TaskVersion).filter(TaskVersion.id == task.current_task_version_id).first()
        published_at = version.published_at.isoformat() if version else None
    pending_count = sum(
        1
        for item in task_submissions
        if item.status in {"submitted", "ai_reviewing", "under_review", "need_revision", "ready_for_review", "resubmitted"}
    )
    manual_review_count = sum(
        1
        for item in task_submissions
        if item.status in MANUAL_REVIEW_ACTIONABLE_STATUSES
    )
    return TaskResponse(
        id=task.id,
        title=task.title,
        description=task.description,
        category=task.category,
        status=task.status,
        start_at=task.start_at,
        end_at=task.end_at,
        output_format=task.output_format,
        ai_features=task.ai_features or {},
        review_policy=task.review_policy or {},
        creation_source=task.creation_source,
        scene_template_version_id=task.scene_template_version_id,
        copied_from_task_id=task.copied_from_task_id,
        parameter_values=task.parameter_values or {},
        current_task_version_id=task.current_task_version_id,
        fields=[_field_payload(field) for field in task.fields],
        rules=[_rule_payload(rule) for rule in task.rules],
        materials=[_material_payload(material) for material in task.materials],
        templates=[_template_payload(template) for template in task.templates],
        assets=[_asset_response(asset) for asset in task.assets],
        submission_count=len(task_submissions),
        pending_count=pending_count,
        manual_review_count=manual_review_count,
        created_at=task.created_at.isoformat() if task.created_at else None,
        updated_at=task.updated_at.isoformat() if task.updated_at else None,
        published_at=published_at,
    )


def _scene_version_response(version: SceneTemplateVersion) -> SceneTemplateVersionResponse:
    spec = version.specification_snapshot or {}
    return SceneTemplateVersionResponse(
        id=version.id,
        scene_template_id=version.scene_template_id,
        display_name=version.display_name,
        academic_year_label=version.academic_year_label,
        parameter_schema=version.parameter_schema or [],
        created_at=version.created_at.isoformat(),
        effective_from=version.effective_from,
        effective_to=version.effective_to,
        is_active=version.is_active,
        specification_summary={
            "materials": [
                {"name": item.get("name"), "required": item.get("required"), "accepted_types": item.get("accepted_types", [])}
                for item in spec.get("materials", [])
            ],
            "fields": [
                {"label": item.get("label"), "data_type": item.get("data_type", "text"), "source_material": item.get("source_material", "")}
                for item in spec.get("fields", [])
            ],
            "rules": [item.get("message") or item.get("name") for item in spec.get("rules", [])],
        },
    )


def _scene_response(scene: SceneTemplate) -> SceneTemplateResponse:
    return SceneTemplateResponse(
        id=scene.id,
        name=scene.name,
        description=scene.description,
        scene_key=scene.scene_key,
        scope=scene.scope,
        status=scene.status,
        category=scene.category,
        versions=[_scene_version_response(item) for item in scene.versions if item.is_active],
    )


def _task_version_response(version: TaskVersion) -> TaskVersionResponse:
    return TaskVersionResponse(
        id=version.id,
        task_id=version.task_id,
        version_no=version.version_no,
        snapshot=version.snapshot or {},
        published_at=version.published_at.isoformat(),
    )


def _submission_response(submission: Submission) -> SubmissionResponse:
    latest_admin_review = None
    if submission.admin_reviews:
        latest_admin_review = sorted(submission.admin_reviews, key=lambda item: (item.created_at, item.id))[-1]
    return SubmissionResponse(
        id=submission.id,
        task_id=submission.task_id,
        task_version_id=submission.task_version_id,
        student_id=submission.student_id,
        title=submission.title,
        status=submission.status,
        current_round=submission.current_round,
        form_payload=submission.form_payload or {},
        files=submission.files or [],
        review_comment=latest_admin_review.comment if latest_admin_review else "",
        reviewed_at=latest_admin_review.created_at.isoformat() if latest_admin_review else None,
    )


def _version_response(version: SubmissionVersion) -> SubmissionVersionResponse:
    return SubmissionVersionResponse(
        id=version.id,
        submission_id=version.submission_id,
        version_no=version.version_no,
        title=version.title,
        status=version.status,
        form_payload=version.form_payload or {},
        files=version.files or [],
        change_summary=version.change_summary or [],
        created_at=version.created_at.isoformat(),
    )


def _archive_item(db: Session, submission: Submission, include_task: bool = False) -> SubmissionArchiveItem:
    versions = _ensure_submission_versions(db, submission)
    latest_version = versions[-1] if versions else None
    latest_review = _review_for_version(db, submission, latest_version) if latest_version else None
    latest_admin_review = _admin_review_for_version(db, submission, latest_version) if latest_version else None
    first_submitted_at = versions[0].created_at.isoformat() if versions else submission.created_at.isoformat()
    latest_submitted_at = latest_version.created_at.isoformat() if latest_version else submission.updated_at.isoformat()
    return SubmissionArchiveItem(
        submission=_submission_response(submission),
        student=_user_profile(submission.student) if submission.student else None,
        task=_task_response(submission.task) if include_task else None,
        latest_version=_version_response(latest_version) if latest_version else None,
        latest_review=_review_response(latest_review) if latest_review else None,
        latest_admin_review=_admin_review_response(latest_admin_review) if latest_admin_review else None,
        first_submitted_at=first_submitted_at,
        latest_submitted_at=latest_submitted_at,
        needs_manual_review=submission.status in MANUAL_REVIEW_ACTIONABLE_STATUSES,
    )


def _submission_dossier(db: Session, submission: Submission) -> SubmissionDossierResponse:
    versions = _ensure_submission_versions(db, submission)
    rounds = _normalize_revision_rounds(db, submission.id)
    version_archives: list[SubmissionVersionArchive] = []
    latest_review = None
    latest_admin_review = None
    for version in versions:
        review = _review_for_version(db, submission, version)
        admin_review = _admin_review_for_version(db, submission, version)
        if review:
            latest_review = review
        if admin_review:
            latest_admin_review = admin_review
        version_archives.append(
            SubmissionVersionArchive(
                version=_version_response(version),
                review=_review_response(review) if review else None,
                admin_review=_admin_review_response(admin_review) if admin_review else None,
            )
        )
    return SubmissionDossierResponse(
        submission=_submission_response(submission),
        task=_task_response(submission.task),
        student=_user_profile(submission.student) if submission.student else None,
        versions=version_archives,
        revision_rounds=[_revision_round_response(item) for item in rounds],
        latest_review=_review_response(latest_review) if latest_review else None,
        latest_admin_review=_admin_review_response(latest_admin_review) if latest_admin_review else None,
        needs_manual_review=submission.status in MANUAL_REVIEW_ACTIONABLE_STATUSES,
    )


def _finding_response(finding: ReviewFinding) -> ReviewFindingResponse:
    return ReviewFindingResponse(
        id=finding.id,
        finding_type=finding.finding_type,
        description=finding.description or "",
        file_name=finding.file_name or "",
        asset_id=finding.asset_id,
        page=finding.page,
        field_key=finding.field_key or "",
        rule_basis=finding.rule_basis or "",
        evidence_text=finding.evidence_text or "",
        risk_level=finding.risk_level or "medium",
        suggestion=finding.suggestion or "",
        status=finding.status or "open",
    )


def _review_response(review: ReviewResult) -> ReviewResponse:
    version_no = None
    db = object_session(review)
    if review.version_id and db:
        version = db.query(SubmissionVersion).filter(SubmissionVersion.id == review.version_id).first()
        version_no = version.version_no if version else None
    return ReviewResponse(
        submission_id=review.submission_id,
        version_id=review.version_id,
        version_no=version_no,
        status=review.status,
        risk_level=review.risk_level,
        route=review.route,
        extracted_fields=review.extracted_fields or {},
        missing_fields=review.missing_fields or [],
        missing_materials=review.missing_materials or [],
        template_errors=review.template_errors or [],
        inconsistent_fields=review.inconsistent_fields or [],
        risk_items=review.risk_items or [],
        suggestions=review.suggestions or [],
        evidence=[EvidenceItem(**item) for item in (review.evidence or [])],
        confidence=review.confidence,
        findings=[_finding_response(item) for item in review.findings],
    )


def _admin_review_response(review: AdminReview) -> AdminReviewResponse:
    version_no = None
    db = object_session(review)
    if review.version_id and db:
        version = db.query(SubmissionVersion).filter(SubmissionVersion.id == review.version_id).first()
        version_no = version.version_no if version else None
    return AdminReviewResponse(
        submission_id=review.submission_id,
        version_id=review.version_id,
        version_no=version_no,
        decision=review.decision,
        comment=review.comment or "",
        ai_status=review.ai_status or "",
        ai_risk_level=review.ai_risk_level or "",
        ai_confidence=review.ai_confidence or 0,
        ai_human_consistent=review.ai_human_consistent,
        reviewed_at=review.created_at.isoformat() if review.created_at else None,
    )


def _review_for_version(db: Session, submission: Submission, version: SubmissionVersion) -> ReviewResult | None:
    return (
        db.query(ReviewResult)
        .filter(ReviewResult.submission_id == submission.id, ReviewResult.version_id == version.id)
        .order_by(desc(ReviewResult.created_at), desc(ReviewResult.id))
        .first()
    )


def _admin_review_for_version(db: Session, submission: Submission, version: SubmissionVersion) -> AdminReview | None:
    return (
        db.query(AdminReview)
        .filter(AdminReview.submission_id == submission.id, AdminReview.version_id == version.id)
        .order_by(desc(AdminReview.created_at), desc(AdminReview.id))
        .first()
    )


def _revision_round_response(round_item: RevisionRound) -> RevisionRoundResponse:
    return RevisionRoundResponse(
        submission_id=round_item.submission_id,
        round_no=round_item.round_no,
        status=round_item.status,
        findings=round_item.findings or [],
        suggestions=round_item.suggestions or [],
        fixed_items=round_item.fixed_items or [],
    )


def _normalize_revision_rounds(db: Session, submission_id: int) -> list[RevisionRound]:
    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    rounds = (
        db.query(RevisionRound)
        .filter(RevisionRound.submission_id == submission_id)
        .order_by(RevisionRound.round_no, RevisionRound.id)
        .all()
    )
    versions = (
        db.query(SubmissionVersion)
        .filter(SubmissionVersion.submission_id == submission_id)
        .order_by(SubmissionVersion.version_no)
        .all()
    )
    changed = False
    latest_by_round: dict[int, RevisionRound] = {}
    for item in rounds:
        current = latest_by_round.get(item.round_no)
        if current is None or (item.created_at, item.id) > (current.created_at, current.id):
            latest_by_round[item.round_no] = item
    duplicate_ids = [item.id for item in rounds if latest_by_round.get(item.round_no) is not item]
    if duplicate_ids:
        db.query(RevisionRound).filter(RevisionRound.id.in_(duplicate_ids)).delete(synchronize_session=False)
        rounds = sorted(latest_by_round.values(), key=lambda item: (item.round_no, item.id))
        changed = True
    for index, item in enumerate(rounds, start=1):
        if item.round_no != index:
            item.round_no = index
            changed = True
    max_round_no = max([item.round_no for item in rounds] or [0])
    max_version_no = max([item.version_no for item in versions] or [0])
    target_round = max(submission.current_round if submission else 1, max_round_no, max_version_no, 1)
    existing_rounds = {item.round_no for item in rounds}
    version_by_no = {item.version_no: item for item in versions}
    for round_no in range(1, target_round + 1):
        if round_no not in existing_rounds:
            version = version_by_no.get(round_no)
            round_payload = RevisionRound(
                submission_id=submission_id,
                round_no=round_no,
                status=(version.status if version else submission.status if submission else "submitted"),
                findings=[],
                suggestions=["历史轮次记录由系统根据补正版本自动补齐。"],
                fixed_items=[],
            )
            if version:
                round_payload.created_at = version.created_at
            db.add(round_payload)
            changed = True
    if submission and submission.current_round != target_round:
        submission.current_round = target_round
        changed = True
    if changed:
        db.commit()
        rounds = (
            db.query(RevisionRound)
            .filter(RevisionRound.submission_id == submission_id)
            .order_by(RevisionRound.round_no, RevisionRound.id)
            .all()
        )
    return rounds


def _latest_submission_per_student_task(submissions: list[Submission]) -> list[Submission]:
    latest: dict[tuple[int, int | None], Submission] = {}
    for submission in submissions:
        key = (submission.task_id, submission.student_id)
        current = latest.get(key)
        if current is None or (submission.updated_at, submission.id) > (current.updated_at, current.id):
            latest[key] = submission
    return sorted(latest.values(), key=lambda item: item.id)


def _latest_version(db: Session, submission_id: int) -> SubmissionVersion | None:
    return (
        db.query(SubmissionVersion)
        .filter(SubmissionVersion.submission_id == submission_id)
        .order_by(desc(SubmissionVersion.version_no), desc(SubmissionVersion.id))
        .first()
    )


def _deduplicate_submission_versions(db: Session, submission_id: int) -> bool:
    versions = (
        db.query(SubmissionVersion)
        .filter(SubmissionVersion.submission_id == submission_id)
        .order_by(SubmissionVersion.version_no, SubmissionVersion.created_at, SubmissionVersion.id)
        .all()
    )
    by_no: dict[int, list[SubmissionVersion]] = {}
    for version in versions:
        by_no.setdefault(version.version_no, []).append(version)
    changed = False
    for duplicates in by_no.values():
        if len(duplicates) <= 1:
            continue
        referenced_ids = {
            item[0]
            for item in db.query(ReviewResult.version_id)
            .filter(ReviewResult.submission_id == submission_id, ReviewResult.version_id.isnot(None))
            .all()
        } | {
            item[0]
            for item in db.query(AdminReview.version_id)
            .filter(AdminReview.submission_id == submission_id, AdminReview.version_id.isnot(None))
            .all()
        }
        keeper = sorted(
            duplicates,
            key=lambda item: (
                1 if item.id in referenced_ids else 0,
                item.created_at,
                item.id,
            ),
        )[-1]
        duplicate_ids = [item.id for item in duplicates if item.id != keeper.id]
        db.query(ReviewResult).filter(ReviewResult.version_id.in_(duplicate_ids)).update(
            {ReviewResult.version_id: keeper.id},
            synchronize_session=False,
        )
        db.query(AdminReview).filter(AdminReview.version_id.in_(duplicate_ids)).update(
            {AdminReview.version_id: keeper.id},
            synchronize_session=False,
        )
        db.query(ReviewFinding).filter(ReviewFinding.version_id.in_(duplicate_ids)).update(
            {ReviewFinding.version_id: keeper.id},
            synchronize_session=False,
        )
        db.query(SubmissionVersion).filter(SubmissionVersion.id.in_(duplicate_ids)).delete(synchronize_session=False)
        changed = True
    return changed


def _ensure_submission_versions(db: Session, submission: Submission) -> list[SubmissionVersion]:
    changed = _deduplicate_submission_versions(db, submission.id)
    if changed:
        db.commit()
    rounds = (
        db.query(RevisionRound)
        .filter(RevisionRound.submission_id == submission.id)
        .order_by(RevisionRound.round_no)
        .all()
    )
    versions = (
        db.query(SubmissionVersion)
        .filter(SubmissionVersion.submission_id == submission.id)
        .order_by(SubmissionVersion.version_no)
        .all()
    )
    by_no = {version.version_no: version for version in versions}
    round_by_no = {round_item.round_no: round_item for round_item in rounds}
    target_round = max(
        submission.current_round or 1,
        max(by_no.keys(), default=0),
        max(round_by_no.keys(), default=0),
        1,
    )
    changed = False
    for version_no in range(1, target_round + 1):
        if version_no in by_no:
            continue
        previous = next((by_no[item] for item in range(version_no - 1, 0, -1) if item in by_no), None)
        round_item = round_by_no.get(version_no)
        use_current_snapshot = version_no == target_round
        version = SubmissionVersion(
            submission_id=submission.id,
            version_no=version_no,
            title=submission.title,
            status=(round_item.status if round_item else submission.status),
            form_payload=(submission.form_payload if use_current_snapshot or previous is None else previous.form_payload) or {},
            files=(submission.files if use_current_snapshot or previous is None else previous.files) or [],
            change_summary=(
                [f"历史第 {version_no} 轮版本由系统根据补正记录自动补齐。"]
                if round_item
                else [f"历史第 {version_no} 轮版本由系统根据当前材料包自动补齐。"]
            ),
        )
        if round_item:
            version.created_at = round_item.created_at
        db.add(version)
        db.flush()
        by_no[version_no] = version
        changed = True
    if submission.current_round != target_round:
        submission.current_round = target_round
        changed = True
    if changed:
        db.commit()
    return (
        db.query(SubmissionVersion)
        .filter(SubmissionVersion.submission_id == submission.id)
        .order_by(SubmissionVersion.version_no)
        .all()
    )


def _diff_submission(previous: SubmissionVersion | None, form_payload: dict, files: list[dict]) -> list[str]:
    if previous is None:
        return ["首次提交材料包"]
    changes: list[str] = []
    old_payload = previous.form_payload or {}
    for key in sorted(set(old_payload) | set(form_payload)):
        if old_payload.get(key) != form_payload.get(key):
            changes.append(f"字段“{key}”已更新")
    old_files = {str(item.get("name", "")) for item in (previous.files or []) if item.get("name")}
    new_files = {str(item.get("name", "")) for item in files if item.get("name")}
    for name in sorted(new_files - old_files):
        changes.append(f"新增材料“{name}”")
    for name in sorted(old_files - new_files):
        changes.append(f"移除材料“{name}”")
    return changes or ["本轮补正提交了新的材料包版本"]


def _create_submission_version(db: Session, submission: Submission, previous: SubmissionVersion | None = None) -> SubmissionVersion:
    version_no = (previous.version_no + 1) if previous else 1
    version = SubmissionVersion(
        submission_id=submission.id,
        version_no=version_no,
        title=submission.title,
        status=submission.status,
        form_payload=submission.form_payload or {},
        files=submission.files or [],
        change_summary=_diff_submission(previous, submission.form_payload or {}, submission.files or []),
    )
    db.add(version)
    submission.current_round = version_no
    return version


def _task_query(db: Session):
    return db.query(ApprovalTask).options(
        selectinload(ApprovalTask.fields),
        selectinload(ApprovalTask.rules),
        selectinload(ApprovalTask.materials),
        selectinload(ApprovalTask.templates),
        selectinload(ApprovalTask.assets),
        selectinload(ApprovalTask.submissions),
    )


def _get_task(db: Session, task_id: int) -> ApprovalTask:
    task = _task_query(db).filter(ApprovalTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task


def _ensure_draft_task(task: ApprovalTask) -> None:
    if task.status != "draft":
        raise HTTPException(status_code=409, detail="only draft tasks can be modified")


def _material_from_payload(material: MaterialRequirement, payload) -> None:
    for key in ["name", "description", "required", "accepted_types", "min_count", "max_count", "requires_template", "missing_message"]:
        value = getattr(payload, key, None)
        if value is not None:
            setattr(material, key, value)
    if material.min_count < 0 or material.max_count < 0 or material.max_count < material.min_count:
        raise HTTPException(status_code=400, detail="invalid material count range")


def _field_from_payload(field: TaskField, payload, material_names: set[str]) -> None:
    for key in ["field_key", "label", "description", "data_type", "required", "source_material", "allow_ai_suggestion"]:
        value = getattr(payload, key, None)
        if value is not None:
            setattr(field, key, value)
    if field.source_material and field.source_material not in material_names:
        raise HTTPException(status_code=400, detail="source_material must reference this task's material")


def _rule_from_payload(rule: TaskRule, payload) -> None:
    for key in ["name", "rule_type", "field_key", "config", "severity", "message", "enabled", "source", "applicant_visible", "applicant_message", "confirmed", "decision"]:
        value = getattr(payload, key, None)
        if value is not None:
            setattr(rule, key, value)
    if rule.decision == "ignored":
        rule.enabled = False
        rule.confirmed = False
    elif rule.confirmed and rule.enabled:
        rule.decision = "active"


def _get_submission(db: Session, submission_id: int) -> Submission:
    submission = (
        db.query(Submission)
        .options(
            selectinload(Submission.task).selectinload(ApprovalTask.fields),
            selectinload(Submission.task).selectinload(ApprovalTask.rules),
            selectinload(Submission.task).selectinload(ApprovalTask.materials),
            selectinload(Submission.task).selectinload(ApprovalTask.templates),
            selectinload(Submission.review_results).selectinload(ReviewResult.findings),
            selectinload(Submission.revision_rounds),
            selectinload(Submission.versions),
        )
        .filter(Submission.id == submission_id)
        .first()
    )
    if not submission:
        raise HTTPException(status_code=404, detail="submission not found")
    return submission


def _task_has_review_basis(task: ApprovalTask) -> bool:
    return bool(task.fields or task.materials or task.templates)


def _task_calibration_stats(db: Session | None, task_id: int | None) -> dict[str, float]:
    if db is None or task_id is None:
        return {"samples": 0, "error_rate": 1.0, "false_approve_rate": 1.0}
    reviews = (
        db.query(AdminReview)
        .join(Submission, Submission.id == AdminReview.submission_id)
        .filter(Submission.task_id == task_id)
        .all()
    )
    samples = len(reviews)
    if not samples:
        return {"samples": 0, "error_rate": 1.0, "false_approve_rate": 1.0}
    consistent = len([item for item in reviews if item.ai_human_consistent])
    false_approve = len(
        [
            item
            for item in reviews
            if item.ai_status in {"ready_for_review", "auto_approved", "approved"}
            and item.final_decision in {"rejected", "need_revision"}
        ]
    )
    return {
        "samples": float(samples),
        "error_rate": 1 - consistent / samples,
        "false_approve_rate": false_approve / samples,
    }


def _is_policy_sampling_hit(submission_id: int | None, sampling_rate: float) -> bool:
    if submission_id is None or sampling_rate <= 0:
        return False
    rate = max(0, min(10000, int(sampling_rate * 10000)))
    bucket = (submission_id * 2654435761) % 10000
    return bucket < rate


def _review_route(
    task: ApprovalTask,
    confidence: int,
    risk_level: str,
    has_blocker: bool,
    db: Session | None = None,
    submission_id: int | None = None,
) -> tuple[str, str]:
    policy = task.review_policy or {}
    mode = policy.get("mode", "calibration")
    auto_threshold = int(float(policy.get("auto_approve_confidence", 0.92)) * 100)
    manual_threshold = int(float(policy.get("manual_review_confidence", 0.75)) * 100)
    min_samples = int(policy.get("min_review_samples", 50) or 0)
    max_error_rate = float(policy.get("max_error_rate", 0.03))
    max_false_approve_rate = float(policy.get("max_false_approve_rate", 0))
    sampling_rate = float(policy.get("sampling_rate", 0.1))
    high_risk_manual = policy.get("high_risk_manual_review", True)
    if not _task_has_review_basis(task):
        return "ready_for_review", "configuration_incomplete"
    if has_blocker:
        return "need_revision", "revision_required"
    if high_risk_manual and risk_level == "high":
        return "ready_for_review", "high_risk_manual_review"
    if confidence < manual_threshold:
        return "ready_for_review", "low_confidence_review"
    if mode == "auto_review" and confidence >= auto_threshold and risk_level == "low":
        return "auto_approved", "auto_approve"
    if mode == "calibration":
        stats = _task_calibration_stats(db, task.id)
        calibrated = (
            stats["samples"] >= min_samples
            and stats["error_rate"] <= max_error_rate
            and stats["false_approve_rate"] <= max_false_approve_rate
        )
        if calibrated and confidence >= auto_threshold and risk_level == "low":
            if _is_policy_sampling_hit(submission_id, sampling_rate):
                return "ready_for_review", "sampling_review"
            return "auto_approved", "calibrated_auto_approve"
        return "ready_for_review", "calibration_review"
    if mode == "assisted_review":
        return "ready_for_review", "assisted_manual_review"
    return "ready_for_review", "manual_review"


DEFAULT_RULE_SPECS = [
    {
        "name": "默认：表格必填字段完整性",
        "rule_type": "required_field",
        "severity": "high",
        "message": "申请表和在线字段中的必填项必须填写完整。",
        "config": {"scope": "form"},
    },
    {
        "name": "默认：必交材料完整性",
        "rule_type": "material_required",
        "severity": "high",
        "message": "材料包必须覆盖任务要求的所有必交材料。",
        "config": {"scope": "materials"},
    },
    {
        "name": "默认：附件类型合规",
        "rule_type": "file_type_allowed",
        "severity": "medium",
        "message": "上传文件类型必须符合附件要求。",
        "config": {"scope": "materials"},
    },
    {
        "name": "默认：模板版本一致",
        "rule_type": "template_version_match",
        "severity": "high",
        "message": "已填写表格必须使用当前任务发布的正式模板。",
        "config": {"scope": "template"},
    },
    {
        "name": "默认：身份字段跨文件一致",
        "rule_type": "identity_consistency",
        "severity": "high",
        "message": "姓名、学号等个人信息必须在表格和证明材料中保持一致。",
        "config": {"field_keywords": ["姓名", "学号", "student_name", "student_id"]},
    },
    {
        "name": "默认：表格内容需有材料依据",
        "rule_type": "cross_file_evidence_required",
        "severity": "high",
        "message": "表格中填写的关键申请信息应能在证明材料中找到依据。",
        "config": {"exclude_sources": ["申请表"]},
    },
    {
        "name": "默认：高风险问题不得自动通过",
        "rule_type": "high_risk_manual_review",
        "severity": "high",
        "message": "存在高风险问题时必须进入人工复核或退回补正。",
        "config": {"scope": "routing"},
    },
]


def _default_task_rules(existing: list[TaskRulePayload]) -> list[TaskRulePayload]:
    existing_types = {rule.rule_type for rule in existing}
    return [
        TaskRulePayload(**item)
        for item in DEFAULT_RULE_SPECS
        if item["rule_type"] not in existing_types
    ]


def _text_key(value: str | None) -> str:
    return re.sub(r"\s+", "", (value or "")).lower()


def _file_extension(file: dict) -> str:
    explicit = str(file.get("type") or "").lower().lstrip(".")
    if explicit:
        return explicit
    return Path(str(file.get("name", ""))).suffix.lower().lstrip(".")


def _asset_for_file(file: dict) -> TaskAsset | None:
    asset_id = file.get("asset_id")
    if not isinstance(asset_id, int):
        return None
    db = file.get("_db")
    if not db:
        return None
    return db.query(TaskAsset).filter(TaskAsset.id == asset_id).first()


def _extract_text_from_path(path: Path, extension: str) -> str:
    parsed = parse_document(path, extension)
    return parsed.text.strip()


def _file_text(file: dict) -> str:
    asset = _asset_for_file(file)
    extension = _file_extension(file)
    if asset and Path(asset.storage_path).exists():
        return _extract_text_from_path(Path(asset.storage_path), extension or asset.file_type)
    return ""


def _file_parse_meta(file: dict) -> dict[str, Any]:
    asset = _asset_for_file(file)
    extension = _file_extension(file)
    if not asset or not Path(asset.storage_path).exists():
        return {
            "parser": "asset_missing",
            "status": "file_corrupt",
            "error_code": "asset_file_missing",
            "warnings": ["未找到服务器保存的真实材料文件。"],
        }
    parsed = parse_document(Path(asset.storage_path), extension or asset.file_type)
    return {"parser": parsed.parser, "status": parsed.status, "error_code": parsed.error_code, "warnings": parsed.warnings}


def _file_search_text(file: dict) -> str:
    return _text_key(" ".join([
        str(file.get("name", "")),
        str(file.get("material_name", "")),
        str(file.get("material_type", "")),
        _file_text(file),
    ]))


def _file_matches_material(file: dict, material: MaterialRequirement) -> bool:
    material_name = _text_key(material.name)
    file_name = _text_key(str(file.get("name", "")))
    search_text = _file_search_text(file)
    tagged_material = _text_key(str(file.get("material_name") or file.get("material_type") or ""))
    extension = _file_extension(file)
    accepted_types = {str(item).lower().lstrip(".") for item in (material.accepted_types or [])}

    if tagged_material:
        return tagged_material == material_name
    if material_name and (material_name in file_name or material_name in search_text):
        return True
    if accepted_types and extension not in accepted_types:
        return False

    if any(keyword in material.name for keyword in ["证明", "证书", "截图", "扫描", "附件"]):
        return extension in {"pdf", "jpg", "jpeg", "png", "webp", "doc", "docx"}
    if any(keyword in material.name for keyword in ["申请表", "表格", "表"]):
        return extension in {"pdf", "doc", "docx", "xls", "xlsx"} and any(keyword in file_name for keyword in ["申请", "表", "form"])
    return False


def _has_material(files: list[dict], material: MaterialRequirement) -> bool:
    return any(_file_matches_material(file, material) for file in files)


def _sanitize_submission_files(
    db: Session,
    task: ApprovalTask,
    files: list[Any],
    user: User,
) -> list[dict[str, Any]]:
    materials_by_id = {material.id: material for material in task.materials}
    sanitized: list[dict[str, Any]] = []
    for file_payload in files:
        file = file_payload.model_dump() if hasattr(file_payload, "model_dump") else dict(file_payload)
        asset_id = file.get("asset_id")
        asset = db.query(TaskAsset).filter(TaskAsset.id == asset_id).first()
        if not asset:
            raise HTTPException(status_code=400, detail=f"asset {asset_id} not found")
        if asset.asset_type != "submission_material":
            raise HTTPException(status_code=400, detail=f"asset {asset_id} is not a submission material")
        if asset.owner_id is not None and asset.owner_id != user.id:
            raise HTTPException(status_code=403, detail=f"asset {asset_id} is not available to current user")
        if asset.owner_id is None:
            raise HTTPException(status_code=403, detail=f"asset {asset_id} has no verified owner")
        path = Path(asset.storage_path)
        if not path.exists():
            raise HTTPException(status_code=400, detail=f"asset {asset_id} file missing")
        if asset.task_id is not None and asset.task_id != task.id:
            raise HTTPException(status_code=400, detail=f"asset {asset_id} is bound to another task")
        material_id = file.get("material_id")
        material_name = str(file.get("material_name") or "").strip()
        if material_id is None:
            raise HTTPException(status_code=400, detail="material_id is required for submitted files")
        if not isinstance(material_id, int) or material_id not in materials_by_id:
            raise HTTPException(status_code=400, detail=f"material_id {material_id} is not configured for this task")
        material = materials_by_id[material_id]
        if material_name and _text_key(material_name) != _text_key(material.name):
            raise HTTPException(status_code=400, detail="material_id and material_name do not match")
        if asset.task_id is None:
            asset.task_id = task.id
        sanitized.append(
            {
                "asset_id": asset.id,
                "name": asset.original_name,
                "type": asset.file_type or Path(asset.original_name).suffix.lower().lstrip("."),
                "material_id": material.id if material else None,
                "material_name": material.name if material else "",
                "download_url": f"/api/assets/{asset.id}/download",
            }
        )
    return sanitized


def _write_application_template_docx(task: ApprovalTask, template: TemplateLibraryItem, target: Path) -> None:
    from docx import Document

    document = Document()
    document.add_heading(template.name or f"{task.title}申请表", level=1)
    document.add_paragraph(f"任务名称：{task.title}")
    document.add_paragraph(f"模板版本：{template.version}")
    document.add_paragraph("填写说明：请按字段要求填写，并与上传证明材料保持一致。")
    table = document.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    headers = table.rows[0].cells
    headers[0].text = "字段名称"
    headers[1].text = "填写内容"
    headers[2].text = "填写说明"
    headers[3].text = "来源材料"
    for field in task.fields:
        row = table.add_row().cells
        row[0].text = field.label
        row[1].text = ""
        row[2].text = field.description or ("必填" if field.required else "选填")
        row[3].text = field.source_material or "申请表"
    document.add_paragraph("申请人签名：")
    document.add_paragraph("日期：")
    document.save(str(target))


def _looks_like_application_form(file: dict, task: ApprovalTask, text: str) -> bool:
    name = _text_key(str(file.get("name", "")))
    tagged = _text_key(str(file.get("material_name") or file.get("material_type") or ""))
    text_key = _text_key(text)
    template_names = [_text_key(template.name) for template in task.templates if template.template_type == "application_form"]
    if "申请表" in tagged or "applicationform" in tagged:
        return True
    if any(item and item in name for item in template_names):
        return True
    if any(keyword in name for keyword in ["申请表", "申请", "form"]):
        return True
    field_hits = sum(1 for field in task.fields if _text_key(field.label) and _text_key(field.label) in text_key)
    return field_hits >= max(2, min(3, len(task.fields)))


def _classify_file(file: dict, task: ApprovalTask, text: str) -> list[str]:
    labels: list[str] = []
    if _looks_like_application_form(file, task, text):
        labels.append("申请表")
    for material in task.materials:
        if _file_matches_material(file, material) and material.name not in labels:
            labels.append(material.name)
    if not labels:
        labels.append("未识别材料")
    return labels


def _extract_label_value(text: str, label: str) -> str:
    if not text or not label:
        return ""
    escaped = re.escape(label)
    patterns = [
        rf"{escaped}\s*[:：]\s*([^\n\r;；,，]+)",
        rf"{escaped}\s+([^\n\r;；,，]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()
    return ""


def _extract_fields_from_text(text: str, task: ApprovalTask) -> dict[str, str]:
    extracted: dict[str, str] = {}
    for field in task.fields:
        value = _extract_label_value(text, field.label) or _extract_label_value(text, field.field_key)
        if value:
            extracted[field.field_key] = value
    return extracted


def _file_contexts(submission: Submission) -> list[dict[str, Any]]:
    db = object_session(submission)
    contexts = []
    for file in submission.files or []:
        enriched = {**file, "_db": db}
        text = _file_text(enriched)
        parse_meta = _file_parse_meta(enriched)
        contexts.append(
            {
                "file": enriched,
                "name": str(file.get("name", "")),
                "asset_id": file.get("asset_id") if isinstance(file.get("asset_id"), int) else None,
                "extension": _file_extension(enriched),
                "text": text,
                "parser": parse_meta["parser"],
                "parse_status": parse_meta["status"],
                "parse_error_code": parse_meta["error_code"],
                "parse_warnings": parse_meta["warnings"],
                "search": _text_key(" ".join([str(file.get("name", "")), str(file.get("material_name", "")), text])),
                "labels": _classify_file(enriched, submission.task, text),
                "extracted_fields": _extract_fields_from_text(text, submission.task),
            }
        )
    return contexts


def _contexts_for_material(contexts: list[dict[str, Any]], material_name: str) -> list[dict[str, Any]]:
    target = _text_key(material_name)
    return [item for item in contexts if any(_text_key(label) == target for label in item["labels"])]


def _merged_extracted_fields(contexts: list[dict[str, Any]]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for item in contexts:
        for key, value in item["extracted_fields"].items():
            merged.setdefault(key, value)
    return merged


def _field_value(field: TaskField, form_payload: dict, extracted_fields: dict[str, str]) -> str:
    return str(form_payload.get(field.field_key) or extracted_fields.get(field.field_key) or "").strip()


def _validate_field_format(field: TaskField, value: str) -> str:
    if not value:
        return ""
    field_type = (field.data_type or "text").lower()
    key = f"{field.field_key} {field.label}".lower()
    if field_type in {"number", "integer"} and not re.fullmatch(r"-?\d+(\.\d+)?", value):
        return f"字段“{field.label}”应填写数字。"
    if field_type == "date" and not re.search(r"\d{4}[-/.年]\d{1,2}([-/.月]\d{1,2})?", value):
        return f"字段“{field.label}”应填写有效日期。"
    if "student_id" in key or "学号" in field.label:
        if not re.fullmatch(r"[A-Za-z0-9]{6,20}", value):
            return f"字段“{field.label}”格式疑似不正确，应为 6-20 位字母或数字。"
    if "phone" in key or "手机号" in field.label or "电话" in field.label:
        if not re.fullmatch(r"1\d{10}", value):
            return f"字段“{field.label}”应为 11 位手机号。"
    return ""


def _context_has_value(context: dict[str, Any], value: str) -> bool:
    return bool(value) and _text_key(value) in context["search"]


def _context_has_unavailable_text(context: dict[str, Any]) -> bool:
    return context.get("parse_status") in BAD_PARSE_STATUSES or (context.get("parse_status") == "partial" and not str(context.get("text", "")).strip())


CHECK_PASS = "PASS"
CHECK_FAIL = "FAIL"
CHECK_UNKNOWN = "UNKNOWN"
CHECK_ERROR = "ERROR"
CHECK_SKIPPED = "SKIPPED"

BAD_PARSE_STATUSES = {"unsupported_format", "file_corrupt", "ocr_failed", "parser_exception"}
SEMANTIC_RULE_TYPES = {"rule_file", "semantic_audit", "semantic_risk", "llm_audit", "llm_required"}
EXECUTED_RULE_TYPES = {
    "required_field",
    "material_required",
    "file_type_allowed",
    "document_parse",
    "template_version_match",
    "identity_consistency",
    "cross_file_evidence_required",
    "high_risk_manual_review",
    "consistency",
    "risk_keyword",
    *SEMANTIC_RULE_TYPES,
}


def _check_result(
    check_type: str,
    status: str,
    required: bool,
    message: str,
    evidence: str = "",
    confidence: int = 100,
    error_code: str = "",
    source_files: list[str] | None = None,
    rule_id: int | None = None,
) -> dict[str, Any]:
    return {
        "check_type": check_type,
        "rule_id": rule_id,
        "status": status,
        "required": required,
        "message": message,
        "evidence": evidence,
        "confidence": confidence,
        "error_code": error_code,
        "source_files": source_files or [],
    }


def _requires_semantic_audit(task: ApprovalTask) -> bool:
    for rule in task.rules:
        config = rule.config or {}
        if rule.enabled and (rule.rule_type in SEMANTIC_RULE_TYPES or config.get("requires_llm") is True):
            return True
    return False


def _context_required_for_review(context: dict[str, Any], task: ApprovalTask) -> bool:
    labels = {_text_key(label) for label in context["labels"]}
    required_materials = {_text_key(material.name) for material in task.materials if material.required}
    if labels & required_materials:
        return True
    source_materials = {_text_key(field.source_material) for field in task.fields if field.required and field.source_material}
    if labels & source_materials:
        return True
    if any(template.template_type == "application_form" and template.status == "published" for template in task.templates):
        return "申请表" in context["labels"]
    return False


def _rule_execution_checks(task: ApprovalTask) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for rule in task.rules:
        if not rule.enabled:
            checks.append(_check_result("rule_execution", CHECK_SKIPPED, False, f"规则“{rule.name}”已禁用。", rule_id=rule.id))
            continue
        if rule.rule_type in EXECUTED_RULE_TYPES:
            checks.append(_check_result("rule_execution", CHECK_PASS, True, f"规则“{rule.name}”已纳入本轮审核。", rule_id=rule.id))
            continue
        required = rule.severity == "high"
        checks.append(
            _check_result(
                "rule_execution",
                CHECK_UNKNOWN,
                required,
                f"规则“{rule.name}”的类型“{rule.rule_type}”当前未被审核器执行。",
                error_code="rule_not_executed",
                rule_id=rule.id,
            )
        )
    return checks


def _build_review(submission: Submission) -> ReviewResponse:
    task = submission.task
    form_payload = submission.form_payload or {}
    contexts = _file_contexts(submission)
    check_results: list[dict[str, Any]] = []
    all_file_text = "\n".join(item["text"] for item in contexts)
    extracted_from_files = _merged_extracted_fields(contexts)
    extracted_fields = {**extracted_from_files, **form_payload}

    check_results.extend(_rule_execution_checks(task))
    for context in contexts:
        parse_status = context.get("parse_status", "success")
        parse_required = _context_required_for_review(context, task)
        if parse_status == "success":
            check_results.append(
                _check_result("document_parse", CHECK_PASS, parse_required, f"文件“{context['name']}”解析完成。", context["text"][:160], source_files=[context["name"]])
            )
        elif parse_status == "partial" and context["text"].strip():
            check_results.append(
                _check_result("document_parse", CHECK_PASS, parse_required, f"文件“{context['name']}”部分解析成功。", context["text"][:160], confidence=75, source_files=[context["name"]])
            )
        elif parse_required:
            status = CHECK_ERROR if parse_status in BAD_PARSE_STATUSES else CHECK_UNKNOWN
            check_results.append(
                _check_result(
                    "document_parse",
                    status,
                    True,
                    f"关键文件“{context['name']}”未获得可审核正文，不能自动通过。",
                    "; ".join(context.get("parse_warnings") or []),
                    confidence=0,
                    error_code=str(context.get("parse_error_code") or parse_status),
                    source_files=[context["name"]],
                )
            )
        else:
            check_results.append(
                _check_result(
                    "document_parse",
                    CHECK_SKIPPED,
                    False,
                    f"选填或未被规则引用的文件“{context['name']}”未获得可审核正文。",
                    "; ".join(context.get("parse_warnings") or []),
                    confidence=0,
                    error_code=str(context.get("parse_error_code") or parse_status),
                    source_files=[context["name"]],
                )
            )

    missing_fields = [
        field.label
        for field in task.fields
        if field.required and not _field_value(field, form_payload, extracted_from_files)
    ]
    for field in task.fields:
        if not field.required:
            continue
        value = _field_value(field, form_payload, extracted_from_files)
        check_results.append(
            _check_result(
                "required_field",
                CHECK_PASS if value else CHECK_FAIL,
                True,
                f"必填字段“{field.label}”{'已填写' if value else '未填写'}。",
                str(value)[:160],
                error_code="" if value else "missing_required_field",
            )
        )

    format_errors = [
        error
        for field in task.fields
        for error in [_validate_field_format(field, _field_value(field, form_payload, extracted_from_files))]
        if error
    ]
    for field in task.fields:
        value = _field_value(field, form_payload, extracted_from_files)
        if not value:
            continue
        error = _validate_field_format(field, value)
        check_results.append(
            _check_result(
                "field_format",
                CHECK_FAIL if error else CHECK_PASS,
                field.required,
                error or f"字段“{field.label}”格式检查通过。",
                value[:160],
                error_code="field_format_invalid" if error else "",
            )
        )

    missing_materials = [
        material.name
        for material in task.materials
        if material.required and not _contexts_for_material(contexts, material.name)
    ]
    for material in task.materials:
        matched_contexts = _contexts_for_material(contexts, material.name)
        if material.required:
            check_results.append(
                _check_result(
                    "material_required",
                    CHECK_PASS if matched_contexts else CHECK_FAIL,
                    True,
                    f"必交材料“{material.name}”{'已匹配' if matched_contexts else '未上传或未识别'}。",
                    ", ".join(item["name"] for item in matched_contexts),
                    error_code="" if matched_contexts else "missing_required_material",
                    source_files=[item["name"] for item in matched_contexts],
                )
            )

    file_type_errors = []
    for material in task.materials:
        accepted = {str(item).lower().lstrip(".") for item in (material.accepted_types or [])}
        if not accepted:
            continue
        for context in _contexts_for_material(contexts, material.name):
            if context["extension"] and context["extension"] not in accepted:
                file_type_errors.append(f"材料“{material.name}”的文件“{context['name']}”类型不符合要求，应为：{', '.join(sorted(accepted))}")
                check_results.append(
                    _check_result("file_type_allowed", CHECK_FAIL, material.required, file_type_errors[-1], context["extension"], error_code="file_type_not_allowed", source_files=[context["name"]])
                )
            else:
                check_results.append(
                    _check_result("file_type_allowed", CHECK_PASS, material.required, f"材料“{material.name}”的文件类型符合要求。", context["extension"], source_files=[context["name"]])
                )

    template_errors = []
    expected_template = next(
        (item for item in task.templates if item.template_type == "application_form" and item.status == "published"),
        None,
    )
    if expected_template:
        application_contexts = [item for item in contexts if "申请表" in item["labels"]]
        matching_template = [
            item for item in application_contexts
            if expected_template.name in str(item["file"].get("name", ""))
        ]
        if not application_contexts:
            template_errors.append("未识别到已填写的申请表。")
            check_results.append(_check_result("template_version_match", CHECK_FAIL, True, "未识别到已填写的申请表。", error_code="application_form_missing"))
        elif not matching_template:
            template_errors.append(f"未识别到当前任务要求的模板版本：{expected_template.version}")
            check_results.append(_check_result("template_version_match", CHECK_FAIL, True, template_errors[-1], error_code="template_version_mismatch", source_files=[item["name"] for item in application_contexts]))
        else:
            check_results.append(_check_result("template_version_match", CHECK_PASS, True, f"申请表模板版本符合要求：{expected_template.version}", source_files=[item["name"] for item in matching_template]))

    inconsistent_fields = []
    semantic_risks = []
    for field in task.fields:
        value = _field_value(field, form_payload, extracted_from_files)
        source_name = field.source_material or ""
        if value and source_name and source_name != "申请表":
            source_contexts = _contexts_for_material(contexts, source_name)
            unavailable_contexts = [context for context in source_contexts if _context_has_unavailable_text(context)]
            if unavailable_contexts:
                check_results.append(
                    _check_result(
                        "cross_file_evidence_required",
                        CHECK_UNKNOWN,
                        True,
                        f"字段“{field.label}”依赖的来源材料“{source_name}”未完成解析，无法判断一致性。",
                        value,
                        confidence=0,
                        error_code="source_material_unreadable",
                        source_files=[item["name"] for item in unavailable_contexts],
                    )
                )
            elif source_contexts and not any(_context_has_value(context, value) for context in source_contexts):
                inconsistent_fields.append(
                    {
                        "field": field.label,
                        "form_value": value,
                        "material_value": "上传材料正文中未识别到该填写值",
                        "source": source_name,
                    }
                )
                check_results.append(_check_result("cross_file_evidence_required", CHECK_FAIL, True, f"字段“{field.label}”未在来源材料“{source_name}”中找到依据。", value, error_code="missing_cross_file_evidence", source_files=[item["name"] for item in source_contexts]))
            elif value and source_name and source_name != "申请表":
                check_results.append(_check_result("cross_file_evidence_required", CHECK_PASS, True, f"字段“{field.label}”可在来源材料“{source_name}”中追溯。", value, source_files=[item["name"] for item in source_contexts]))

        if value and field.label in {"姓名", "学号"}:
            evidence_contexts = [item for item in contexts if "申请表" not in item["labels"]]
            unavailable_contexts = [context for context in evidence_contexts if _context_has_unavailable_text(context)]
            if unavailable_contexts:
                check_results.append(
                    _check_result(
                        "identity_consistency",
                        CHECK_UNKNOWN,
                        True,
                        f"身份字段“{field.label}”依赖的证明材料未完成解析，无法判断一致性。",
                        value,
                        confidence=0,
                        error_code="identity_evidence_unreadable",
                        source_files=[item["name"] for item in unavailable_contexts],
                    )
                )
            elif evidence_contexts and not any(_context_has_value(context, value) for context in evidence_contexts):
                inconsistent_fields.append(
                    {
                        "field": field.label,
                        "form_value": value,
                        "material_value": "证明材料中未识别到相同个人信息",
                        "source": "证明材料",
                    }
                )
                check_results.append(_check_result("identity_consistency", CHECK_FAIL, True, f"身份字段“{field.label}”未在证明材料中找到一致信息。", value, error_code="identity_not_confirmed", source_files=[item["name"] for item in evidence_contexts]))
            elif value and evidence_contexts:
                check_results.append(_check_result("identity_consistency", CHECK_PASS, True, f"身份字段“{field.label}”在证明材料中可追溯。", value, source_files=[item["name"] for item in evidence_contexts]))

    for rule in task.rules:
        if not rule.enabled:
            continue
        if rule.rule_type == "rule_file":
            semantic_risks.append(f"已加载管理员规则文件“{rule.name}”，需结合文件内容进行语义审核。")
        if rule.rule_type == "risk_keyword":
            keywords = [str(item) for item in (rule.config or {}).get("keywords", [])]
            hit = next((keyword for keyword in keywords if _text_key(keyword) in _text_key(all_file_text)), "")
            if hit:
                semantic_risks.append(rule.message or f"材料中命中风险关键词“{hit}”。")

    deterministic_findings = [
        *[{"finding_type": "missing_field", "description": item, "risk_level": "medium"} for item in missing_fields],
        *[{"finding_type": "missing_material", "description": item, "risk_level": "high"} for item in missing_materials],
        *[{"finding_type": "format_error", "description": item, "risk_level": "medium"} for item in format_errors],
        *[{"finding_type": "template_error", "description": item, "risk_level": "medium"} for item in template_errors],
        *[{"finding_type": "cross_file_inconsistency", "description": str(item), "risk_level": "high"} for item in inconsistent_fields],
    ]
    semantic_required = _requires_semantic_audit(task)
    llm_result = (
        semantic_audit(
            task={
                "title": task.title,
                "description": task.description,
                "fields": [{"field_key": field.field_key, "label": field.label, "source_material": field.source_material} for field in task.fields],
                "materials": [{"name": material.name, "description": material.description} for material in task.materials],
                "rules": [{"name": rule.name, "type": rule.rule_type, "message": rule.message} for rule in task.rules if rule.enabled],
            },
            form_payload=form_payload,
            documents=[
                {
                    "file_name": item["name"],
                    "labels": item["labels"],
                    "parser": item["parser"],
                    "text": item["text"][:3000],
                }
                for item in contexts
            ],
            deterministic_findings=deterministic_findings,
        )
        if semantic_required
        else {"enabled": False, "status": CHECK_SKIPPED, "findings": [], "summary": "未配置必需语义规则，跳过大模型语义审核。", "risk_level": "low", "error_code": "", "confidence": 100}
    )
    llm_findings = [item for item in llm_result.get("findings", []) if isinstance(item, dict)]
    if semantic_required:
        llm_status = str(llm_result.get("status") or CHECK_UNKNOWN)
        check_results.append(
            _check_result(
                "semantic_audit",
                llm_status if llm_status in {CHECK_PASS, CHECK_FAIL, CHECK_UNKNOWN, CHECK_ERROR} else CHECK_UNKNOWN,
                True,
                str(llm_result.get("summary") or "语义审核未形成明确结论。"),
                confidence=int(llm_result.get("confidence") or 0),
                error_code=str(llm_result.get("error_code") or ""),
                source_files=[item["name"] for item in contexts],
            )
        )
    if llm_result.get("summary") and llm_result.get("enabled"):
        semantic_risks.append(f"LLM 语义审核：{llm_result['summary']}")
    for item in llm_findings:
        if item.get("risk_level") in {"medium", "high"}:
            semantic_risks.append(str(item.get("description") or "大模型发现语义风险"))

    suggestions = [f"请补充“{item}”，或在申请表中填写该字段。" for item in missing_fields]
    suggestions.extend(
        next((material.missing_message for material in task.materials if material.name == item), "")
        or f"请补充“{item}”，系统需要该材料完成一致性核验。"
        for item in missing_materials
    )
    suggestions.extend(f"{item}，请按字段说明修正。" for item in format_errors)
    suggestions.extend(f"{item}，请重新上传符合要求的文件。" for item in file_type_errors)
    suggestions.extend(f"{item}，请下载任务模板库中的正式模板重新填写。" for item in template_errors)
    suggestions.extend(f"请核对“{item.get('field', '')}”，并上传可证明该内容的材料。" for item in inconsistent_fields)
    suggestions.extend(str(item.get("suggestion")) for item in llm_findings if item.get("suggestion"))
    if not suggestions:
        suggestions.append("材料包达到任务要求，系统将根据审批策略进入自动审批或复核队列。")

    evidence = [
        {
            "field_key": field.field_key,
            "source_file": contexts[0]["name"] if contexts else "未上传文件",
            "page": 1 if contexts else None,
            "text": (
                str(extracted_fields.get(field.field_key, ""))[:120]
                or all_file_text[:120]
                or f"根据字段“{field.label}”的配置完成结构化检查。"
            ),
            "confidence": 0.86,
        }
        for field in task.fields[:3]
    ]
    llm_high_risks = [item for item in llm_findings if item.get("risk_level") == "high"]
    blockers = [*missing_fields, *missing_materials, *format_errors, *file_type_errors, *inconsistent_fields, *template_errors, *llm_high_risks]
    required_failures = [item for item in check_results if item["required"] and item["status"] == CHECK_FAIL]
    required_unknowns = [item for item in check_results if item["required"] and item["status"] in {CHECK_UNKNOWN, CHECK_ERROR}]
    has_blocker = bool(required_failures)
    lacks_review_basis = not _task_has_review_basis(task)
    risk_level = (
        "medium"
        if lacks_review_basis or required_unknowns
        else "high"
        if missing_materials or inconsistent_fields or file_type_errors or llm_high_risks
        else "medium"
        if missing_fields or template_errors or format_errors
        else "low"
    )
    confidence = max(35, 94 - 8 * len(blockers) - 10 * len(required_unknowns) - 4 * len(semantic_risks))
    db = object_session(submission)
    if required_failures:
        status, route = "need_revision", "revision_required"
    elif required_unknowns:
        status, route = "ready_for_review", "required_check_incomplete"
    else:
        status, route = _review_route(task, confidence, risk_level, has_blocker, db, submission.id)
    if lacks_review_basis:
        suggestions = ["该任务尚未配置字段、必交材料或表格模板，管理员需要先补全审批依据。"]
    if required_unknowns:
        suggestions.extend(f"{item['message']} 请由管理员人工复核。" for item in required_unknowns)
    check_risk_items = [
        f"CHECK {item['status']} [{item['check_type']}]: {item['message']}"
        for item in check_results
        if item["status"] in {CHECK_UNKNOWN, CHECK_ERROR}
    ]
    return ReviewResponse(
        submission_id=submission.id,
        version_id=None,
        version_no=submission.current_round,
        status=status,
        risk_level=risk_level,
        route=route,
        extracted_fields=extracted_fields,
        missing_fields=missing_fields,
        missing_materials=missing_materials,
        template_errors=[*template_errors, *format_errors, *file_type_errors],
        inconsistent_fields=inconsistent_fields,
        risk_items=[
            *check_risk_items,
            *semantic_risks,
            *(["任务配置不完整，无法形成可解释审批结论"] if lacks_review_basis else []),
            *(["存在必需检查未完成，禁止自动通过"] if required_unknowns else []),
            *(["存在阻断项，需要补正"] if status == "need_revision" else []),
        ],
        suggestions=suggestions,
        evidence=[EvidenceItem(**item) for item in evidence],
        confidence=confidence,
        findings=[],
    )


def _first_file_for_material(submission: Submission, material_name: str) -> dict:
    files = [{**file, "_db": object_session(submission)} for file in (submission.files or [])]
    material = next((item for item in submission.task.materials if item.name == material_name), None)
    if material:
        return next((file for file in files if _file_matches_material(file, material)), {})
    return files[0] if files else {}


def _build_findings(submission: Submission, review: ReviewResponse, version: SubmissionVersion | None) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    field_by_label = {field.label: field for field in submission.task.fields}
    rule_by_type = {rule.rule_type: rule for rule in submission.task.rules if rule.enabled}

    for label in review.missing_fields:
        field = field_by_label.get(label)
        rule = rule_by_type.get("required_field")
        findings.append(
            ReviewFinding(
                submission_id=submission.id,
                version_id=version.id if version else None,
                finding_type="missing_field",
                description=f"必填字段“{label}”未填写。",
                field_key=field.field_key if field else "",
                rule_basis=(rule.message if rule else "任务字段配置：必填字段不能为空。"),
                evidence_text="表单字段为空",
                risk_level="medium",
                suggestion=f"请补充“{label}”，并确保与证明材料一致。",
            )
        )

    for material_name in review.missing_materials:
        material = next((item for item in submission.task.materials if item.name == material_name), None)
        findings.append(
            ReviewFinding(
                submission_id=submission.id,
                version_id=version.id if version else None,
                finding_type="missing_material",
                description=f"缺少必交材料“{material_name}”。",
                rule_basis=material.description if material else "附件材料要求：必交材料必须上传。",
                evidence_text="当前材料包未匹配到该材料名称或内容。",
                risk_level="high",
                suggestion=(material.missing_message if material and material.missing_message else f"请上传“{material_name}”。"),
            )
        )

    for item in review.template_errors:
        file = _first_file_for_material(submission, "申请表")
        findings.append(
            ReviewFinding(
                submission_id=submission.id,
                version_id=version.id if version else None,
                finding_type="template_error",
                description=item,
                file_name=str(file.get("name", "")),
                asset_id=file.get("asset_id") if isinstance(file.get("asset_id"), int) else None,
                page=1 if file else None,
                rule_basis="文档结构规则：申请表必须使用当前任务发布的模板版本。",
                evidence_text=f"识别到模板版本：{file.get('template_version', '未识别')}" if file else "未上传申请表",
                risk_level="medium",
                suggestion="请下载当前任务提供的正式模板重新填写并上传。",
            )
        )

    for item in review.inconsistent_fields:
        source = str(item.get("source", ""))
        file = _first_file_for_material(submission, source)
        findings.append(
            ReviewFinding(
                submission_id=submission.id,
                version_id=version.id if version else None,
                finding_type="cross_file_inconsistency",
                description=f"字段“{item.get('field', '')}”与来源材料不一致或未能在材料中追溯。",
                file_name=str(file.get("name", "")),
                asset_id=file.get("asset_id") if isinstance(file.get("asset_id"), int) else None,
                page=1 if file else None,
                field_key=str(item.get("field", "")),
                rule_basis="跨文件一致性规则：表格填写值应能在来源证明材料中找到依据。",
                evidence_text=f"表格值：{item.get('form_value', '')}；材料识别：{item.get('material_value', '')}",
                risk_level="high",
                suggestion=f"请核对“{item.get('field', '')}”填写内容，并补充可证明该内容的材料。",
            )
        )

    for item in review.risk_items:
        if item == "存在阻断项，需要补正":
            continue
        findings.append(
            ReviewFinding(
                submission_id=submission.id,
                version_id=version.id if version else None,
                finding_type="semantic_risk",
                description=item,
                rule_basis="大模型语义审核/管理员风险规则：材料语义需要人工关注。",
                evidence_text=item,
                risk_level="medium",
                suggestion="请管理员结合材料原文确认该风险是否成立。",
            )
        )

    if not findings and review.status in {"ready_for_review", "auto_approved"}:
        findings.append(
            ReviewFinding(
                submission_id=submission.id,
                version_id=version.id if version else None,
                finding_type="pass_evidence",
                description="材料包通过程序规则、结构规则、跨文件匹配和语义审核的初步检查。",
                rule_basis="审批策略：未发现明显问题且置信度达到路由阈值。",
                evidence_text="字段、模板、附件和一致性检查均未发现明显问题。",
                risk_level="low",
                suggestion="进入人工复核或自动审批路径。",
                status="resolved",
            )
        )
    return findings


def _persist_review_result(
    db: Session,
    submission: Submission,
    version: SubmissionVersion,
    review: ReviewResponse,
) -> ReviewResult:
    review_row = ReviewResult(
        submission_id=submission.id,
        version_id=version.id,
        status=review.status,
        risk_level=review.risk_level,
        route=review.route,
        extracted_fields=review.extracted_fields,
        missing_fields=review.missing_fields,
        missing_materials=review.missing_materials,
        inconsistent_fields=review.inconsistent_fields,
        template_errors=review.template_errors,
        risk_items=review.risk_items,
        suggestions=review.suggestions,
        evidence=[item.model_dump() for item in review.evidence],
        confidence=review.confidence,
    )
    db.add(review_row)
    db.flush()
    findings = _build_findings(submission, review, version)
    for finding in findings:
        finding.review_result_id = review_row.id
        db.add(finding)
    db.query(RevisionRound).filter(
        RevisionRound.submission_id == submission.id,
        RevisionRound.round_no == version.version_no,
    ).delete(synchronize_session=False)
    db.add(
        RevisionRound(
            submission_id=submission.id,
            round_no=version.version_no,
            status=review.status,
            findings=[_finding_response(item).model_dump() for item in findings],
            suggestions=review.suggestions,
            fixed_items=[],
        )
    )
    return review_row


def execute_review_for_submission(
    db: Session,
    submission: Submission,
    actor_id: int | None = None,
    reason: str = "internal_ai_review",
) -> ReviewResult:
    if submission.status in TERMINAL_SUBMISSION_STATUSES:
        raise HTTPException(status_code=409, detail=f"cannot review terminal submission in status {submission.status}")
    if submission.status not in REVIEW_RUN_SOURCE_STATUSES:
        raise HTTPException(status_code=409, detail=f"cannot review submission in status {submission.status}")
    version = _latest_version(db, submission.id)
    if version is None:
        version = _create_submission_version(db, submission)
        db.flush()
    _transition_submission_status(
        db,
        submission,
        "ai_reviewing",
        "system_ai",
        actor_id,
        reason,
        version,
    )
    review = _build_review(submission)
    _transition_submission_status(
        db,
        submission,
        review.status,
        "system_ai",
        actor_id,
        f"{reason}: {review.route}",
        version,
    )
    return _persist_review_result(db, submission, version, review)


def ensure_downloadable_task_assets(db: Session) -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    changed = False
    tasks = _task_query(db).order_by(ApprovalTask.id).all()
    for task in tasks:
        for template in task.templates:
            existing_asset_id = _extract_asset_id(template.download_url)
            existing_asset = db.query(TaskAsset).filter(TaskAsset.id == existing_asset_id).first() if existing_asset_id else None
            if existing_asset and existing_asset.description != "根据历史任务配置生成的可下载模板说明。":
                continue
            stored_name = f"{uuid4().hex}.docx"
            target = UPLOAD_DIR / stored_name
            _write_application_template_docx(task, template, target)
            if existing_asset:
                existing_asset.original_name = f"{template.name or task.title}.docx"
                existing_asset.stored_name = stored_name
                existing_asset.file_type = "docx"
                existing_asset.content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                existing_asset.size = target.stat().st_size
                existing_asset.storage_path = str(target)
                existing_asset.description = "根据任务字段生成的可填写申请表模板。"
                asset = existing_asset
            else:
                asset = TaskAsset(
                    task_id=task.id,
                    asset_type="template",
                    original_name=f"{template.name or task.title}.docx",
                    stored_name=stored_name,
                    file_type="docx",
                    content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    size=target.stat().st_size,
                    storage_path=str(target),
                    description="根据任务字段生成的可填写申请表模板。",
                )
                db.add(asset)
                db.flush()
            template.file_type = "docx"
            template.download_url = f"/api/assets/{asset.id}/download"
            changed = True
        for rule in task.rules:
            if rule.rule_type != "rule_file" or _extract_asset_id(str((rule.config or {}).get("download_url", ""))):
                continue
            filename = str((rule.config or {}).get("filename") or rule.name or "规则文件")
            content = (
                f"{task.title}\n\n"
                f"规则名称：{rule.name}\n"
                f"规则类型：{rule.rule_type}\n"
                f"严重程度：{rule.severity}\n"
                f"提示：{rule.message}\n\n"
                "该文件由系统根据历史规则配置生成。新上传的规则文件会保存原始文件内容。\n"
            ).encode("utf-8")
            stored_name = f"{uuid4().hex}.txt"
            target = UPLOAD_DIR / stored_name
            target.write_bytes(content)
            asset = TaskAsset(
                task_id=task.id,
                asset_type="rule_file",
                original_name=f"{filename}.txt" if "." not in filename else filename,
                stored_name=stored_name,
                file_type="txt",
                content_type="text/plain; charset=utf-8",
                size=len(content),
                storage_path=str(target),
                description="根据历史规则配置生成的可下载规则说明。",
            )
            db.add(asset)
            db.flush()
            rule.config = {**(rule.config or {}), "asset_id": asset.id, "download_url": f"/api/assets/{asset.id}/download"}
            changed = True
    if changed:
        db.commit()


def seed_database(db: Session) -> None:
    seed_builtin_scene_templates(db)
    admin = db.query(User).filter(User.email == "admin@campus.local").first()
    if not admin:
        admin = User(name="管理员", email="admin@campus.local", password_hash=_hash_password("admin123"), role="admin")
        db.add(admin)
    student = db.query(User).filter(User.email == "student@campus.local").first()
    if not student:
        student = User(name="学生用户", email="student@campus.local", password_hash=_hash_password("student123"), role="student")
        db.add(student)
    db.flush()

    if db.query(ApprovalTask).count() > 0:
        ensure_downloadable_task_assets(db)
        db.commit()
        return

    task = ApprovalTask(
        owner_id=admin.id,
        title="创新创业学分认定",
        description="核验证书、项目证明、申请表和学分认定规则，生成补正建议与复核意见。",
        category="credit_recognition",
        status="published",
        start_at="2026-06-01",
        end_at="2026-07-10",
        output_format="review_report",
        ai_features={"template_draft": True, "field_suggestion": True, "rule_draft": True},
        review_policy={
            "mode": "calibration",
            "min_review_samples": 50,
            "max_error_rate": 0.03,
            "max_false_approve_rate": 0,
            "auto_approve_confidence": 0.92,
            "manual_review_confidence": 0.75,
            "sampling_rate": 0.1,
            "high_risk_manual_review": True,
        },
    )
    db.add(task)
    db.flush()
    db.add_all(
        [
            TaskField(task_id=task.id, field_key="student_name", label="姓名", description="申请学生真实姓名", source_material="申请表"),
            TaskField(task_id=task.id, field_key="student_id", label="学号", description="学生身份识别字段", source_material="申请表"),
            TaskField(task_id=task.id, field_key="project_level", label="项目级别", description="项目或成果认定级别", data_type="enum", source_material="项目证明"),
            TaskRule(task_id=task.id, name="身份一致性", rule_type="consistency", field_key="student_name", config={"compare_sources": ["申请表", "证明材料"]}, severity="high", message="申请表姓名必须与证明材料一致。"),
            TaskRule(task_id=task.id, name="材料完整性", rule_type="material_required", config={"required_materials": ["申请表", "项目证明", "签字页"]}, severity="high", message="缺少必交材料时需要退回补充。"),
            MaterialRequirement(task_id=task.id, name="申请表", description="学生填写并签字的认定申请表。", required=True, accepted_types=["docx", "pdf"], missing_message="请上传本任务提供的标准申请表，并确认已完成签字。"),
            MaterialRequirement(task_id=task.id, name="项目证明", description="能够证明项目级别、时间和学生参与情况的材料。", required=True, accepted_types=["pdf", "jpg", "png"], missing_message="请补充能够证明项目级别和本人参与情况的材料。"),
            TemplateLibraryItem(task_id=task.id, name="创新创业学分认定申请表", template_type="application_form", file_type="docx", source="uploaded_by_admin", version="2026-v1", description="申请人必须下载并使用的标准申请表。", fields=[{"field_key": "student_name"}, {"field_key": "student_id"}, {"field_key": "project_level"}], related_rules=[{"rule_type": "template_version_match"}], status="published", download_url="/templates/innovation-credit-2026.docx"),
        ]
    )
    db.flush()
    submission = Submission(
        task_id=task.id,
        student_id=student.id,
        title="创新创业学分认定提交",
        status="need_revision",
        current_round=2,
        form_payload={"student_name": "李明", "student_id": "2026123001", "project_level": ""},
        files=[{"name": "申请表-旧版.pdf", "type": "pdf", "template_version": "2024-v1"}, {"name": "项目证明.jpg", "type": "jpg"}],
    )
    db.add(submission)
    db.flush()
    db.add(
        SubmissionVersion(
            submission_id=submission.id,
            version_no=1,
            title=submission.title,
            status=submission.status,
            form_payload=submission.form_payload,
            files=submission.files,
            change_summary=["演示数据：首次提交"],
        )
    )
    db.add_all(
        [
            RevisionRound(submission_id=submission.id, round_no=1, status="need_revision", findings=[{"type": "missing_material", "message": "缺少签字页"}], suggestions=["请上传包含本人签字和日期的签字页。"], fixed_items=[]),
            RevisionRound(submission_id=submission.id, round_no=2, status="need_revision", findings=[{"type": "template_error", "message": "申请表模板版本不正确"}], suggestions=["请下载 2026-v1 版本申请表重新填写。"], fixed_items=["已补充项目证明"]),
        ]
    )
    db.add(
        TemplateLibraryItem(
            name="通用补正意见模板",
            template_type="review_comment",
            file_type="text",
            source="ai_generated",
            version="v1",
            description="用于生成常见缺材料、错字段和模板版本错误的反馈文案。",
            status="draft",
        )
    )
    db.flush()
    version = TaskVersion(task_id=task.id, version_no=1, snapshot={**task_snapshot(task), "version_no": 1})
    db.add(version)
    db.flush()
    task.current_task_version_id = version.id
    db.commit()
    ensure_downloadable_task_assets(db)


@router.get("/health")
def health():
    return {"status": "ok", "service": "campus-agent-api"}


@router.post("/auth/register", response_model=AuthResponse)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if payload.role != "student":
        raise HTTPException(status_code=400, detail="public registration cannot create admin users")
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="email already registered")
    user = User(name=payload.name, email=payload.email, password_hash=_hash_password(payload.password), role="student")
    db.add(user)
    db.commit()
    db.refresh(user)
    return AuthResponse(token=_make_token(user), user=_user_profile(user))


@router.post("/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email, User.password_hash == _hash_password(payload.password)).first()
    if not user:
        raise HTTPException(status_code=401, detail="invalid email or password")
    return AuthResponse(token=_make_token(user), user=_user_profile(user))


@router.get("/tasks", response_model=List[TaskResponse])
def list_tasks(db: Session = Depends(get_db)):
    return [_task_response(task) for task in _task_query(db).order_by(ApprovalTask.id).all()]


@router.post("/tasks", response_model=TaskResponse)
def create_task(payload: TaskCreateRequest, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    if payload.status == "published":
        raise HTTPException(status_code=400, detail="use publish endpoint to publish tasks")
    if payload.creation_source != "custom":
        raise HTTPException(status_code=400, detail="use the dedicated scene or history creation endpoint")
    task = create_custom_task(db, payload, current_admin.id)
    asset_ids = {
        asset_id
        for asset_id in [_extract_asset_id(template.download_url) for template in payload.templates]
        if asset_id is not None
    }
    for rule in payload.rules:
        config_asset_id = rule.config.get("asset_id")
        if isinstance(config_asset_id, int):
            asset_ids.add(config_asset_id)
        else:
            asset_id = _extract_asset_id(str(rule.config.get("download_url", "")))
            if asset_id is not None:
                asset_ids.add(asset_id)
    if asset_ids:
        db.query(TaskAsset).filter(TaskAsset.id.in_(asset_ids)).update({"task_id": task.id}, synchronize_session=False)
    db.commit()
    ensure_downloadable_task_assets(db)
    return _task_response(_get_task(db, task.id))


@router.get("/scene-templates", response_model=List[SceneTemplateResponse])
def list_scene_templates(db: Session = Depends(get_db)):
    scenes = (
        db.query(SceneTemplate)
        .options(selectinload(SceneTemplate.versions))
        .filter(SceneTemplate.status == "active", SceneTemplate.scope.in_(["system_builtin", "school_recommended"]))
        .order_by(SceneTemplate.id)
        .all()
    )
    return [_scene_response(scene) for scene in scenes]


@router.post("/tasks/from-scene", response_model=TaskResponse)
def create_task_from_scene_endpoint(payload: CreateFromSceneRequest, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    version = (
        db.query(SceneTemplateVersion)
        .options(selectinload(SceneTemplateVersion.scene_template))
        .filter(SceneTemplateVersion.id == payload.scene_template_version_id, SceneTemplateVersion.is_active == True)
        .first()
    )
    if not version:
        raise HTTPException(status_code=404, detail="scene template version not found")
    task = create_task_from_scene(db, version, payload.title, payload.description, current_admin.id)
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.post("/tasks/copy", response_model=TaskResponse)
def copy_task_endpoint(payload: CopyTaskRequest, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    source = _get_task(db, payload.source_task_id)
    task = copy_task_from_history(db, source, payload.title, payload.description, current_admin.id)
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.get("/tasks/{task_id}/publish-check", response_model=PublishCheckResponse)
def task_publish_check(task_id: int, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    return check_task_publish_ready(_get_task(db, task_id))


@router.post("/tasks/{task_id}/publish", response_model=TaskVersionResponse)
def publish_task_endpoint(task_id: int, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    if task.status != "draft":
        raise HTTPException(status_code=409, detail="only draft tasks can be published")
    version, check = publish_task(db, task)
    db.commit()
    db.refresh(version)
    return _task_version_response(version)


@router.get("/tasks/{task_id}/applicant-requirements", response_model=ApplicantTaskRequirementsResponse)
def applicant_task_requirements(task_id: int, db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    if task.status != "published" or not task.current_task_version_id:
        raise HTTPException(status_code=404, detail="published task version not found")
    version = db.query(TaskVersion).filter(TaskVersion.id == task.current_task_version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="published task version not found")
    return applicant_requirements_from_snapshot(version.snapshot or {}, version.id, task.id)


@router.get("/templates", response_model=List[TemplateLibraryItemResponse])
def list_templates(db: Session = Depends(get_db)):
    return [_template_response(item) for item in db.query(TemplateLibraryItem).order_by(TemplateLibraryItem.id).all()]


@router.post("/templates", response_model=TemplateLibraryItemResponse)
def create_template(payload: TemplateLibraryItemPayload, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    item = TemplateLibraryItem(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return _template_response(item)


@router.post("/assets", response_model=TaskAssetResponse)
async def upload_asset(
    asset_type: str = Form("template"),
    task_id: int | None = Form(None),
    description: str = Form(""),
    file: UploadFile = File(...),
    current_user: User = Depends(_current_user),
    db: Session = Depends(get_db),
):
    if asset_type not in {"template", "rule_file", "supporting_template", "submission_material", "sample", "other"}:
        raise HTTPException(status_code=400, detail="invalid asset type")
    if task_id is not None:
        _get_task(db, task_id)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "upload.bin").suffix
    stored_name = f"{uuid4().hex}{suffix}"
    target = UPLOAD_DIR / stored_name
    content = await file.read()
    target.write_bytes(content)
    asset = TaskAsset(
        task_id=task_id,
        owner_id=current_user.id,
        asset_type=asset_type,
        original_name=file.filename or stored_name,
        stored_name=stored_name,
        file_type=suffix.lstrip("."),
        content_type=file.content_type or "application/octet-stream",
        size=len(content),
        storage_path=str(target),
        description=description,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return _asset_response(asset)


@router.get("/assets/{asset_id}/download")
def download_asset(
    asset_id: int,
    current_user: User = Depends(_current_user),
    db: Session = Depends(get_db),
):
    asset = db.query(TaskAsset).filter(TaskAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="asset not found")
    if current_user.role != "admin":
        is_public_task_asset = asset.asset_type in {"template", "rule_file", "supporting_template"} and asset.task_id is not None
        if asset.owner_id != current_user.id and not is_public_task_asset:
            raise HTTPException(status_code=403, detail="cannot download another user's asset")
    path = Path(asset.storage_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="asset file missing")
    return FileResponse(path, media_type=asset.content_type, filename=asset.original_name)


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: int, db: Session = Depends(get_db)):
    return _task_response(_get_task(db, task_id))


@router.get("/tasks/{task_id}/submissions", response_model=List[SubmissionArchiveItem])
def list_task_submissions(
    task_id: int,
    current_admin: User = Depends(_current_admin),
    db: Session = Depends(get_db),
):
    _get_task(db, task_id)
    submissions = (
        db.query(Submission)
        .options(
            selectinload(Submission.student),
            selectinload(Submission.task).selectinload(ApprovalTask.fields),
            selectinload(Submission.task).selectinload(ApprovalTask.rules),
            selectinload(Submission.task).selectinload(ApprovalTask.materials),
            selectinload(Submission.task).selectinload(ApprovalTask.templates),
            selectinload(Submission.task).selectinload(ApprovalTask.assets),
        )
        .filter(Submission.task_id == task_id)
        .order_by(desc(Submission.updated_at), desc(Submission.id))
        .all()
    )
    return [_archive_item(db, item) for item in _latest_submission_per_student_task(submissions)]


@router.patch("/tasks/{task_id}", response_model=TaskResponse)
def update_task(task_id: int, payload: TaskUpdateRequest, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    if payload.title is not None:
        task.title = payload.title
    if payload.description is not None:
        task.description = payload.description
    if payload.start_at is not None:
        task.start_at = payload.start_at
    if payload.end_at is not None:
        task.end_at = payload.end_at
    if payload.status is not None:
        if payload.status == "published" and task.status != "published":
            raise HTTPException(status_code=400, detail="use publish endpoint to publish tasks")
        task.status = payload.status
    if payload.parameter_values is not None:
        task.parameter_values = payload.parameter_values
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.post("/tasks/{task_id}/materials", response_model=TaskResponse)
def create_task_material(task_id: int, payload: MaterialRequirementPayload, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    material = MaterialRequirement(task_id=task.id, **payload.model_dump())
    _material_from_payload(material, payload)
    db.add(material)
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.patch("/tasks/{task_id}/materials/{material_id}", response_model=TaskResponse)
def update_task_material(task_id: int, material_id: int, payload: MaterialRequirementPayload, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    material = db.query(MaterialRequirement).filter(MaterialRequirement.task_id == task.id, MaterialRequirement.id == material_id).first()
    if not material:
        raise HTTPException(status_code=404, detail="material not found")
    old_name = material.name
    _material_from_payload(material, payload)
    if old_name != material.name:
        for field in task.fields:
            if field.source_material == old_name:
                field.source_material = material.name
        for rule in task.rules:
            config = rule.config or {}
            if isinstance(config.get("required_materials"), list):
                config["required_materials"] = [material.name if item == old_name else item for item in config["required_materials"]]
                rule.config = config
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.delete("/tasks/{task_id}/materials/{material_id}", response_model=TaskResponse)
def delete_task_material(task_id: int, material_id: int, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    material = db.query(MaterialRequirement).filter(MaterialRequirement.task_id == task.id, MaterialRequirement.id == material_id).first()
    if not material:
        raise HTTPException(status_code=404, detail="material not found")
    referenced = [field.label for field in task.fields if field.source_material == material.name]
    referenced += [rule.name for rule in task.rules if material.name in str(rule.config or {})]
    if referenced:
        raise HTTPException(status_code=409, detail=f"material is referenced by fields or rules: {', '.join(referenced)}")
    db.delete(material)
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.post("/tasks/{task_id}/fields", response_model=TaskResponse)
def create_task_field(task_id: int, payload: TaskFieldPayload, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    if db.query(TaskField).filter(TaskField.task_id == task.id, TaskField.field_key == payload.field_key).first():
        raise HTTPException(status_code=409, detail="field_key already exists")
    field = TaskField(task_id=task.id, **payload.model_dump(exclude={"id"}))
    _field_from_payload(field, payload, {material.name for material in task.materials})
    db.add(field)
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.patch("/tasks/{task_id}/fields/{field_key}", response_model=TaskResponse)
def update_task_field(task_id: int, field_key: str, payload: TaskFieldUpdatePayload, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    field = db.query(TaskField).filter(TaskField.task_id == task.id, TaskField.field_key == field_key).first()
    if not field:
        raise HTTPException(status_code=404, detail="field not found")
    next_key = payload.field_key or field.field_key
    if next_key != field.field_key and db.query(TaskField).filter(TaskField.task_id == task.id, TaskField.field_key == next_key).first():
        raise HTTPException(status_code=409, detail="field_key already exists")
    old_key = field.field_key
    _field_from_payload(field, payload, {material.name for material in task.materials})
    if old_key != field.field_key:
        for rule in task.rules:
            if rule.field_key == old_key:
                rule.field_key = field.field_key
            config = rule.config or {}
            if isinstance(config.get("required_fields"), list):
                config["required_fields"] = [field.field_key if item == old_key else item for item in config["required_fields"]]
                rule.config = config
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.delete("/tasks/{task_id}/fields/{field_key}", response_model=TaskResponse)
def delete_task_field(task_id: int, field_key: str, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    field = db.query(TaskField).filter(TaskField.task_id == task.id, TaskField.field_key == field_key).first()
    if not field:
        raise HTTPException(status_code=404, detail="field not found")
    referenced = [
        rule.name
        for rule in task.rules
        if rule.field_key == field.field_key or field.field_key in (rule.config or {}).get("required_fields", [])
    ]
    if referenced:
        raise HTTPException(status_code=409, detail=f"field is referenced by rules: {', '.join(referenced)}")
    db.delete(field)
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.patch("/tasks/{task_id}/rules/{rule_id}", response_model=TaskResponse)
def update_task_rule(task_id: int, rule_id: int, payload: TaskRuleUpdatePayload, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    rule = db.query(TaskRule).filter(TaskRule.task_id == task.id, TaskRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="rule not found")
    if rule.source == "system_default" and payload.decision == "ignored":
        raise HTTPException(status_code=409, detail="system_default rule cannot be ignored")
    _rule_from_payload(rule, payload)
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.post("/tasks/{task_id}/rules/{rule_id}/confirm", response_model=TaskResponse)
def confirm_task_rule(task_id: int, rule_id: int, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    rule = db.query(TaskRule).filter(TaskRule.task_id == task.id, TaskRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="rule not found")
    if rule.source == "system_default":
        raise HTTPException(status_code=409, detail="system_default rule does not require confirmation")
    rule.confirmed = True
    rule.enabled = True
    rule.decision = "active"
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.post("/tasks/{task_id}/rules/{rule_id}/ignore", response_model=TaskResponse)
def ignore_task_rule(task_id: int, rule_id: int, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    _ensure_draft_task(task)
    rule = db.query(TaskRule).filter(TaskRule.task_id == task.id, TaskRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="rule not found")
    if rule.source == "system_default":
        raise HTTPException(status_code=409, detail="system_default rule cannot be ignored")
    rule.confirmed = False
    rule.enabled = False
    rule.decision = "ignored"
    db.commit()
    return _task_response(_get_task(db, task.id))


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int, current_admin: User = Depends(_current_admin), db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    if task.status != "draft":
        raise HTTPException(status_code=409, detail="only draft tasks can be deleted")
    db.delete(task)
    db.commit()
    return {"deleted": True, "id": task_id}


@router.post("/tasks/{task_id}/submissions", response_model=SubmissionResponse)
def create_submission(
    task_id: int,
    payload: SubmissionCreateRequest,
    current_user: User = Depends(_current_user),
    db: Session = Depends(get_db),
):
    task = _get_task(db, task_id)
    if task.status != "published" or not task.current_task_version_id:
        raise HTTPException(status_code=409, detail="task is not published")
    existing = (
        db.query(Submission)
        .filter(Submission.task_id == task_id, Submission.student_id == current_user.id)
        .order_by(desc(Submission.updated_at), desc(Submission.id))
        .first()
    )
    if existing and existing.status in TERMINAL_SUBMISSION_STATUSES:
        raise HTTPException(status_code=409, detail=f"cannot resubmit terminal submission in status {existing.status}")
    try:
        files = _sanitize_submission_files(db, task, payload.files, current_user)
        if existing:
            previous = _latest_version(db, existing.id)
            existing.title = payload.title or existing.title
            existing.task_version_id = task.current_task_version_id
            existing.form_payload = payload.form_payload
            existing.files = files
            version = _create_submission_version(db, existing, previous)
            db.flush()
            _transition_submission_status(
                db,
                existing,
                "resubmitted",
                "applicant_resubmit",
                current_user.id,
                "applicant submitted a new material package",
                version,
            )
            execute_review_for_submission(db, existing, actor_id=None, reason="resubmission_internal_review")
            _commit_or_rollback(db)
            db.refresh(existing)
            return _submission_response(existing)
        submission = Submission(
            task_id=task_id,
            task_version_id=task.current_task_version_id,
            student_id=current_user.id,
            title=payload.title,
            status="submitted",
            current_round=1,
            form_payload=payload.form_payload,
            files=files,
        )
        db.add(submission)
        db.flush()
        _create_submission_version(db, submission)
        db.flush()
        execute_review_for_submission(db, submission, actor_id=None, reason="initial_internal_review")
        _commit_or_rollback(db)
        db.refresh(submission)
        return _submission_response(submission)
    except Exception:
        db.rollback()
        raise


@router.get("/submissions", response_model=List[SubmissionResponse])
def list_submissions(current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    query = db.query(Submission).order_by(Submission.id)
    if current_user.role != "admin":
        query = query.filter(Submission.student_id == current_user.id)
    return [_submission_response(item) for item in query.all()]


@router.get("/submissions/archive", response_model=List[SubmissionArchiveItem])
def list_my_submission_archive(current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    query = (
        db.query(Submission)
        .options(
            selectinload(Submission.student),
            selectinload(Submission.task).selectinload(ApprovalTask.fields),
            selectinload(Submission.task).selectinload(ApprovalTask.rules),
            selectinload(Submission.task).selectinload(ApprovalTask.materials),
            selectinload(Submission.task).selectinload(ApprovalTask.templates),
            selectinload(Submission.task).selectinload(ApprovalTask.assets),
        )
        .order_by(desc(Submission.updated_at), desc(Submission.id))
    )
    if current_user.role != "admin":
        query = query.filter(Submission.student_id == current_user.id)
    submissions = _latest_submission_per_student_task(query.all())
    return [_archive_item(db, item, include_task=True) for item in submissions]


@router.get("/submissions/{submission_id}", response_model=SubmissionResponse)
def get_submission(submission_id: int, current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    return _submission_response(submission)


@router.get("/submissions/{submission_id}/dossier", response_model=SubmissionDossierResponse)
def get_submission_dossier(submission_id: int, current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    return _submission_dossier(db, submission)


@router.post("/submissions/{submission_id}/resubmit", response_model=SubmissionResponse)
def resubmit(
    submission_id: int,
    payload: SubmissionCreateRequest,
    current_user: User = Depends(_current_user),
    db: Session = Depends(get_db),
):
    submission = _get_submission(db, submission_id)
    if submission.student_id != current_user.id:
        raise HTTPException(status_code=403, detail="cannot resubmit another user's submission")
    if submission.status in TERMINAL_SUBMISSION_STATUSES:
        raise HTTPException(status_code=409, detail=f"cannot resubmit terminal submission in status {submission.status}")
    try:
        files = _sanitize_submission_files(db, submission.task, payload.files, current_user)
        previous = _latest_version(db, submission.id)
        submission.title = payload.title or submission.title
        submission.form_payload = payload.form_payload
        submission.files = files
        version = _create_submission_version(db, submission, previous)
        db.flush()
        _transition_submission_status(
            db,
            submission,
            "resubmitted",
            "applicant_resubmit",
            current_user.id,
            "applicant resubmitted materials",
            version,
        )
        execute_review_for_submission(db, submission, actor_id=None, reason="resubmission_internal_review")
        _commit_or_rollback(db)
        db.refresh(submission)
        return _submission_response(submission)
    except Exception:
        db.rollback()
        raise


@router.post("/submissions/{submission_id}/run-review", response_model=ReviewResponse)
def run_review(
    submission_id: int,
    current_user: User = Depends(_current_user),
    db: Session = Depends(get_db),
):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    try:
        reason = "admin_rerun_review" if current_user.role == "admin" else "applicant_rerun_review"
        review_row = execute_review_for_submission(db, submission, actor_id=current_user.id, reason=reason)
        _commit_or_rollback(db)
        db.refresh(review_row)
        return _review_response(review_row)
    except Exception:
        db.rollback()
        raise


@router.get("/submissions/{submission_id}/review", response_model=ReviewResponse)
def get_review(submission_id: int, current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    version = _latest_version(db, submission.id)
    if version:
        review = _review_for_version(db, submission, version)
        if not review:
            raise HTTPException(status_code=404, detail="review not found")
        return _review_response(review)
    raise HTTPException(status_code=404, detail="review not found")


@router.get("/submissions/{submission_id}/versions/{version_no}/review", response_model=ReviewResponse)
def get_version_review(
    submission_id: int,
    version_no: int,
    current_user: User = Depends(_current_user),
    db: Session = Depends(get_db),
):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    version = (
        db.query(SubmissionVersion)
        .filter(SubmissionVersion.submission_id == submission.id, SubmissionVersion.version_no == version_no)
        .first()
    )
    if not version:
        raise HTTPException(status_code=404, detail="version not found")
    review = _review_for_version(db, submission, version)
    if review:
        return _review_response(review)
    raise HTTPException(status_code=404, detail="review not found for this version")


@router.get("/submissions/{submission_id}/versions/{version_no}/admin-review", response_model=AdminReviewResponse)
def get_version_admin_review(
    submission_id: int,
    version_no: int,
    current_user: User = Depends(_current_user),
    db: Session = Depends(get_db),
):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    version = (
        db.query(SubmissionVersion)
        .filter(SubmissionVersion.submission_id == submission.id, SubmissionVersion.version_no == version_no)
        .first()
    )
    if not version:
        raise HTTPException(status_code=404, detail="version not found")
    review = _admin_review_for_version(db, submission, version)
    if review:
        return _admin_review_response(review)
    raise HTTPException(status_code=404, detail="admin review not found for this version")


@router.get("/submissions/{submission_id}/revision-rounds", response_model=List[RevisionRoundResponse])
def get_revision_rounds(submission_id: int, current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    _ensure_submission_versions(db, submission)
    rounds = _normalize_revision_rounds(db, submission_id)
    return [_revision_round_response(item) for item in rounds]


@router.get("/submissions/{submission_id}/versions", response_model=List[SubmissionVersionResponse])
def get_submission_versions(submission_id: int, current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    versions = _ensure_submission_versions(db, submission)
    return [_version_response(item) for item in versions]


@router.get("/submissions/{submission_id}/findings", response_model=List[ReviewFindingResponse])
def get_submission_findings(submission_id: int, current_user: User = Depends(_current_user), db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id)
    _ensure_can_access_submission(current_user, submission)
    findings = (
        db.query(ReviewFinding)
        .filter(ReviewFinding.submission_id == submission_id)
        .order_by(desc(ReviewFinding.created_at), desc(ReviewFinding.id))
        .all()
    )
    return [_finding_response(item) for item in findings]


@router.post("/submissions/{submission_id}/admin-review", response_model=AdminReviewResponse)
def admin_review(
    submission_id: int,
    payload: AdminReviewRequest,
    current_admin: User = Depends(_current_admin),
    db: Session = Depends(get_db),
):
    submission = _get_submission(db, submission_id)
    version = _latest_version(db, submission.id)
    previous_status = submission.status
    if previous_status not in MANUAL_REVIEW_ACTIONABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"cannot manually review submission in status {previous_status}")
    latest_review = (
        db.query(ReviewResult)
        .filter(ReviewResult.submission_id == submission.id)
        .filter(ReviewResult.version_id == version.id if version else True)
        .order_by(desc(ReviewResult.created_at), desc(ReviewResult.id))
        .first()
    )
    ai_status = latest_review.status if latest_review else ""
    ai_positive = ai_status in {"ready_for_review", "auto_approved", "approved"}
    human_positive = payload.decision == "approved"
    ai_human_consistent = bool(ai_status) and ai_positive == human_positive
    try:
        _transition_submission_status(
            db,
            submission,
            payload.decision,
            "admin_review",
            current_admin.id,
            payload.comment or "manual admin review",
            version,
        )
        review_row = AdminReview(
            submission_id=submission.id,
            version_id=version.id if version else None,
            reviewer_id=current_admin.id,
            decision=payload.decision,
            comment=payload.comment,
            ai_status=ai_status,
            ai_risk_level=latest_review.risk_level if latest_review else "",
            ai_confidence=latest_review.confidence if latest_review else 0,
            final_decision=payload.decision,
            previous_status=previous_status,
            new_status=payload.decision,
            modified_findings=payload.modified_findings,
            ai_human_consistent=ai_human_consistent,
        )
        db.add(review_row)
        _commit_or_rollback(db)
        db.refresh(review_row)
        return _admin_review_response(review_row)
    except Exception:
        db.rollback()
        raise


@router.get("/dashboard/admin", response_model=DashboardResponse)
def admin_dashboard(db: Session = Depends(get_db)):
    tasks = _task_query(db).order_by(ApprovalTask.id).all()
    submissions = _latest_submission_per_student_task(db.query(Submission).order_by(Submission.id).all())
    pending = [item for item in submissions if item.status in {"submitted", "ai_reviewing", "under_review", "need_revision", "ready_for_review", "resubmitted"}]
    total = len(submissions)
    passed = len([item for item in submissions if item.status in {"approved", "auto_approved"}])
    need_revision = len([item for item in submissions if item.status == "need_revision"])
    admin_reviews = db.query(AdminReview).all()
    consistent = len([item for item in admin_reviews if item.ai_human_consistent])
    auto_approved = len([item for item in submissions if item.status == "auto_approved"])
    avg_round = sum((item.current_round or 1) for item in submissions) / total if total else 0
    findings = db.query(ReviewFinding).all()
    finding_counts: dict[str, int] = {}
    for finding in findings:
        finding_counts[finding.finding_type] = finding_counts.get(finding.finding_type, 0) + 1
    major_error = max(finding_counts.items(), key=lambda item: item[1])[0] if finding_counts else "暂无"
    return DashboardResponse(
        metrics=[
            DashboardMetric(label="已发布任务", value=str(len([task for task in tasks if task.status == "published"]))),
            DashboardMetric(label="申请数量", value=str(total), trend=f"待处理 {len(pending)}"),
            DashboardMetric(label="通过率", value=f"{(passed / total * 100):.0f}%" if total else "0%", trend=f"补正率 {(need_revision / total * 100):.0f}%" if total else "补正率 0%"),
            DashboardMetric(label="平均补正轮次", value=f"{avg_round:.1f}", trend=f"主要错误：{major_error}"),
            DashboardMetric(label="人工复核比例", value=f"{(len(admin_reviews) / total * 100):.0f}%" if total else "0%", trend=f"AI 人工一致率 {(consistent / len(admin_reviews) * 100):.0f}%" if admin_reviews else "AI 人工一致率 0%"),
            DashboardMetric(label="自动审批", value=str(auto_approved), trend="误差需由人工复核闭环校准"),
        ],
        tasks=[_task_response(task) for task in tasks],
        submissions=[_submission_response(item) for item in submissions],
        alerts=["系统已保存 AI 结论、人工结论、结构化问题、补正版本和复核一致性数据"],
    )


@router.get("/dashboard/evaluation")
def evaluation_dashboard(db: Session = Depends(get_db)):
    submissions = _latest_submission_per_student_task(db.query(Submission).order_by(Submission.id).all())
    admin_reviews = db.query(AdminReview).order_by(AdminReview.id).all()
    findings = db.query(ReviewFinding).order_by(ReviewFinding.id).all()
    return build_evaluation_report(submissions, admin_reviews, findings)


@router.get("/dashboard/student", response_model=DashboardResponse)
def student_dashboard(student_id: int | None = Query(default=None), db: Session = Depends(get_db)):
    tasks = _task_query(db).filter(ApprovalTask.status == "published").order_by(ApprovalTask.id).all()
    if student_id is None:
        default_student = db.query(User).filter(User.email == "student@campus.local").first()
        student_id = default_student.id if default_student else None
    mine_query = db.query(Submission).order_by(Submission.id)
    mine = _latest_submission_per_student_task(mine_query.filter(Submission.student_id == student_id).all()) if student_id else []
    return DashboardResponse(
        metrics=[
            DashboardMetric(label="可参与任务", value=str(len(tasks))),
            DashboardMetric(label="我的提交", value=str(len(mine))),
            DashboardMetric(label="待补正", value=str(len([item for item in mine if item.status == "need_revision"]))),
            DashboardMetric(label="已通过", value=str(len([item for item in mine if item.status in {"approved", "auto_approved"}]))),
        ],
        tasks=[_task_response(task) for task in tasks],
        submissions=[_submission_response(item) for item in mine],
        alerts=["可查看 AI 审批意见，并按补正建议重新提交材料包"],
    )


@router.post("/ai/template-draft", response_model=TemplateDraftResponse)
def template_draft(payload: TemplateDraftRequest):
    fields = [
        TaskFieldPayload(
            field_key=f"field_{index + 1}",
            label=description[:24],
            description=description,
            source_material="管理员确认后设置",
        )
        for index, description in enumerate(payload.field_descriptions)
    ]
    if not fields:
        fields = [
            TaskFieldPayload(field_key="student_name", label="姓名", description="申请学生姓名"),
            TaskFieldPayload(field_key="student_id", label="学号", description="申请学生学号"),
        ]
    return TemplateDraftResponse(
        title=f"{payload.task_goal}表格草案",
        fields=fields,
        notes=["该草案仅用于初始化配置，需要管理员确认字段含义、必填状态和材料来源。"],
    )


@router.post("/ai/rule-draft", response_model=RuleDraftResponse)
def rule_draft(payload: RuleDraftRequest):
    return RuleDraftResponse(
        rules=[
            TaskRulePayload(
                name="材料完整性检查",
                rule_type="material_required",
                config={"description": payload.rule_description},
                severity="high",
                message="根据管理员描述生成的规则草案，需要确认后启用。",
            )
        ],
        warnings=["自然语言规则需要转为结构化条件后才能作为正式审核规则。"],
    )
