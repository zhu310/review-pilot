"""Pydantic contracts for Campus Agent APIs."""

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class UserProfile(BaseModel):
    id: int
    name: str
    email: str
    role: str


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    email: str
    password: str = Field(..., min_length=6)
    role: str = "student"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str


class AuthResponse(BaseModel):
    token: str
    user: UserProfile


class TaskFieldPayload(BaseModel):
    id: Optional[int] = None
    field_key: str
    label: str
    description: str = ""
    data_type: str = "text"
    required: bool = True
    source_material: str = ""
    allow_ai_suggestion: bool = True


class TaskRulePayload(BaseModel):
    id: Optional[int] = None
    name: str
    rule_type: str
    field_key: Optional[str] = None
    config: Dict[str, Any] = Field(default_factory=dict)
    severity: str = "medium"
    message: str = ""
    enabled: bool = True
    source: str = "custom"
    applicant_visible: bool = True
    applicant_message: str = ""
    confirmed: bool = True
    decision: str = "active"


class ReviewPolicyPayload(BaseModel):
    mode: str = "calibration"
    min_review_samples: int = 50
    max_error_rate: float = 0.03
    max_false_approve_rate: float = 0
    auto_approve_confidence: float = 0.92
    manual_review_confidence: float = 0.75
    sampling_rate: float = 0.1
    high_risk_manual_review: bool = True


class MaterialRequirementPayload(BaseModel):
    name: str
    description: str = ""
    required: bool = True
    accepted_types: List[str] = Field(default_factory=list)
    min_count: int = 1
    max_count: int = 1
    requires_template: bool = False
    missing_message: str = ""


class MaterialRequirementResponse(MaterialRequirementPayload):
    id: int


class TaskStatus(str, Enum):
    draft = "draft"
    published = "published"
    closed = "closed"
    archived = "archived"


class TemplateLibraryItemPayload(BaseModel):
    name: str
    template_type: str = "application_form"
    file_type: str = "docx"
    source: str = "uploaded_by_admin"
    version: str = "v1"
    description: str = ""
    fields: List[Dict[str, Any]] = Field(default_factory=list)
    related_rules: List[Dict[str, Any]] = Field(default_factory=list)
    status: str = "draft"
    download_url: str = ""


class TemplateLibraryItemResponse(TemplateLibraryItemPayload):
    id: int
    task_id: Optional[int] = None


class TaskAssetResponse(BaseModel):
    id: int
    task_id: Optional[int] = None
    asset_type: str
    original_name: str
    file_type: str = ""
    content_type: str = "application/octet-stream"
    size: int = 0
    description: str = ""
    download_url: str


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    description: str = ""
    category: str = "general"
    status: TaskStatus = TaskStatus.draft
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    output_format: str = "review_report"
    ai_features: Dict[str, bool] = Field(default_factory=dict)
    review_policy: ReviewPolicyPayload = Field(default_factory=ReviewPolicyPayload)
    fields: List[TaskFieldPayload] = Field(default_factory=list)
    rules: List[TaskRulePayload] = Field(default_factory=list)
    materials: List[MaterialRequirementPayload] = Field(default_factory=list)
    templates: List[TemplateLibraryItemPayload] = Field(default_factory=list)
    creation_source: Literal["scene", "history", "custom"] = "custom"
    scene_template_version_id: Optional[int] = None
    copied_from_task_id: Optional[int] = None
    parameter_values: Dict[str, Any] = Field(default_factory=dict)


class TaskUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = None
    description: Optional[str] = None
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    status: Optional[TaskStatus] = None
    parameter_values: Optional[Dict[str, Any]] = None


class TaskFieldUpdatePayload(TaskFieldPayload):
    id: Optional[int] = None
    field_key: Optional[str] = None
    label: Optional[str] = None
    description: Optional[str] = None
    data_type: Optional[str] = None
    required: Optional[bool] = None
    source_material: Optional[str] = None
    allow_ai_suggestion: Optional[bool] = None


class TaskRuleUpdatePayload(TaskRulePayload):
    id: Optional[int] = None
    name: Optional[str] = None
    rule_type: Optional[str] = None
    field_key: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    severity: Optional[str] = None
    message: Optional[str] = None
    enabled: Optional[bool] = None
    source: Optional[str] = None
    applicant_visible: Optional[bool] = None
    applicant_message: Optional[str] = None
    confirmed: Optional[bool] = None
    decision: Optional[str] = None


class TaskResponse(TaskCreateRequest):
    id: int
    creation_source: Literal["scene", "history", "custom"] = "custom"
    scene_template_version_id: Optional[int] = None
    copied_from_task_id: Optional[int] = None
    parameter_values: Dict[str, Any] = Field(default_factory=dict)
    current_task_version_id: Optional[int] = None
    materials: List[MaterialRequirementResponse] = Field(default_factory=list)
    submission_count: int = 0
    pending_count: int = 0
    manual_review_count: int = 0
    assets: List[TaskAssetResponse] = Field(default_factory=list)
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    published_at: Optional[str] = None


class SubmissionCreateRequest(BaseModel):
    student_id: Optional[int] = None
    title: str
    form_payload: Dict[str, Any] = Field(default_factory=dict)
    files: List["SubmissionFilePayload"] = Field(default_factory=list)


class SubmissionFilePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: int
    material_name: str = ""
    material_id: Optional[int] = None
    name: str = ""
    type: str = ""
    download_url: str = ""
    template_version: str = ""

    @model_validator(mode="before")
    @classmethod
    def reject_client_trusted_fields(cls, data):
        if not isinstance(data, dict):
            return data
        forbidden = {
            "content_text",
            "parser",
            "parse_status",
            "parse_warning",
            "parse_warnings",
            "extracted_fields",
            "ocr_text",
            "ocr_content",
            "template_validation",
            "template_validation_result",
            "template_valid",
        }
        present = sorted(forbidden & set(data))
        if present:
            raise ValueError(f"client cannot provide trusted review fields: {', '.join(present)}")
        return data


class SubmissionResponse(BaseModel):
    id: int
    task_id: int
    task_version_id: Optional[int] = None
    student_id: Optional[int] = None
    title: str
    status: str
    current_round: int = 1
    form_payload: Dict[str, Any]
    files: List[Dict[str, Any]]
    review_comment: str = ""
    reviewed_at: Optional[str] = None


class EvidenceItem(BaseModel):
    field_key: str
    source_file: str
    page: Optional[int] = None
    text: str
    confidence: float = 0.0


class ReviewFindingResponse(BaseModel):
    id: Optional[int] = None
    finding_type: str
    description: str
    file_name: str = ""
    asset_id: Optional[int] = None
    page: Optional[int] = None
    field_key: str = ""
    rule_basis: str = ""
    evidence_text: str = ""
    risk_level: str = "medium"
    suggestion: str = ""
    status: str = "open"


class ReviewResponse(BaseModel):
    submission_id: int
    version_id: Optional[int] = None
    version_no: Optional[int] = None
    status: str
    risk_level: str
    route: str
    extracted_fields: Dict[str, Any]
    missing_fields: List[str]
    missing_materials: List[str]
    template_errors: List[str]
    inconsistent_fields: List[Dict[str, Any]]
    risk_items: List[str]
    suggestions: List[str]
    evidence: List[EvidenceItem]
    confidence: int
    findings: List[ReviewFindingResponse] = Field(default_factory=list)


class SubmissionVersionResponse(BaseModel):
    id: int
    submission_id: int
    version_no: int
    title: str
    status: str
    form_payload: Dict[str, Any]
    files: List[Dict[str, Any]]
    change_summary: List[str]
    created_at: str


class RevisionRoundResponse(BaseModel):
    submission_id: int
    round_no: int
    status: str
    findings: List[Dict[str, Any]]
    suggestions: List[str]
    fixed_items: List[str] = Field(default_factory=list)


class AdminReviewRequest(BaseModel):
    decision: Literal["approved", "rejected", "need_revision"]
    comment: str = ""
    modified_findings: List[Dict[str, Any]] = Field(default_factory=list)


class AdminReviewResponse(BaseModel):
    submission_id: int
    version_id: Optional[int] = None
    version_no: Optional[int] = None
    decision: str
    comment: str
    ai_status: str = ""
    ai_risk_level: str = ""
    ai_confidence: int = 0
    ai_human_consistent: bool = False
    reviewed_at: Optional[str] = None


class SubmissionArchiveItem(BaseModel):
    submission: SubmissionResponse
    student: Optional[UserProfile] = None
    task: Optional[TaskResponse] = None
    latest_version: Optional[SubmissionVersionResponse] = None
    latest_review: Optional[ReviewResponse] = None
    latest_admin_review: Optional[AdminReviewResponse] = None
    first_submitted_at: Optional[str] = None
    latest_submitted_at: Optional[str] = None
    needs_manual_review: bool = False


class SubmissionVersionArchive(BaseModel):
    version: SubmissionVersionResponse
    review: Optional[ReviewResponse] = None
    admin_review: Optional[AdminReviewResponse] = None


class SubmissionDossierResponse(BaseModel):
    submission: SubmissionResponse
    task: TaskResponse
    student: Optional[UserProfile] = None
    versions: List[SubmissionVersionArchive] = Field(default_factory=list)
    revision_rounds: List[RevisionRoundResponse] = Field(default_factory=list)
    latest_review: Optional[ReviewResponse] = None
    latest_admin_review: Optional[AdminReviewResponse] = None
    needs_manual_review: bool = False


class DashboardMetric(BaseModel):
    label: str
    value: str
    trend: str = ""


class DashboardResponse(BaseModel):
    metrics: List[DashboardMetric]
    tasks: List[TaskResponse]
    submissions: List[SubmissionResponse]
    alerts: List[str]


class SceneTemplateVersionResponse(BaseModel):
    id: int
    scene_template_id: int
    display_name: str
    academic_year_label: Optional[str] = None
    parameter_schema: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: str
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    is_active: bool
    specification_summary: Dict[str, Any] = Field(default_factory=dict)


class SceneTemplateResponse(BaseModel):
    id: int
    name: str
    description: str
    scene_key: str
    scope: str
    status: str
    category: str
    versions: List[SceneTemplateVersionResponse] = Field(default_factory=list)


class CreateFromSceneRequest(BaseModel):
    scene_template_version_id: int
    title: Optional[str] = None
    description: Optional[str] = None


class CopyTaskRequest(BaseModel):
    source_task_id: int
    title: Optional[str] = None
    description: Optional[str] = None


class PublishCheckResponse(BaseModel):
    can_publish: bool
    blocking_errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    suggestions: List[str] = Field(default_factory=list)
    missing_parameters: List[str] = Field(default_factory=list)
    confirmed_rules_count: int = 0
    applicant_visible_requirements: List[Dict[str, Any]] = Field(default_factory=list)


class TaskVersionResponse(BaseModel):
    id: int
    task_id: int
    version_no: int
    snapshot: Dict[str, Any]
    published_at: str


class ApplicantTaskRequirementsResponse(BaseModel):
    task_id: int
    task_version_id: int
    title: str
    description: str
    required_materials: List[Dict[str, Any]] = Field(default_factory=list)
    optional_materials: List[Dict[str, Any]] = Field(default_factory=list)
    fields: List[Dict[str, Any]] = Field(default_factory=list)
    templates: List[Dict[str, Any]] = Field(default_factory=list)
    public_parameters: List[Dict[str, Any]] = Field(default_factory=list)
    public_rules: List[str] = Field(default_factory=list)


class TemplateDraftRequest(BaseModel):
    task_goal: str
    field_descriptions: List[str] = Field(default_factory=list)


class TemplateDraftResponse(BaseModel):
    title: str
    fields: List[TaskFieldPayload]
    notes: List[str]


class RuleDraftRequest(BaseModel):
    rule_description: str


class RuleDraftResponse(BaseModel):
    rules: List[TaskRulePayload]
    warnings: List[str]
