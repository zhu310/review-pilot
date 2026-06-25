export type UserRole = 'admin' | 'student'

export interface UserProfile {
  id: number
  name: string
  email: string
  role: UserRole
}

export interface AuthResponse {
  token: string
  user: UserProfile
}

export interface TaskField {
  id?: number | null
  field_key: string
  label: string
  description: string
  data_type: string
  required: boolean
  source_material: string
  allow_ai_suggestion: boolean
}

export interface TaskRule {
  id?: number | null
  name: string
  rule_type: string
  field_key?: string | null
  config: Record<string, unknown>
  severity: string
  message: string
  enabled: boolean
  source?: string
  applicant_visible?: boolean
  applicant_message?: string
  confirmed?: boolean
  decision?: string
}

export interface ReviewPolicy {
  mode: 'calibration' | 'assisted_review' | 'auto_review' | 'suspended'
  min_review_samples: number
  max_error_rate: number
  max_false_approve_rate: number
  auto_approve_confidence: number
  manual_review_confidence: number
  sampling_rate: number
  high_risk_manual_review: boolean
}

export interface MaterialRequirement {
  id: number
  name: string
  description: string
  required: boolean
  accepted_types: string[]
  min_count: number
  max_count: number
  requires_template: boolean
  missing_message: string
}

export interface TemplateLibraryItem {
  id: number
  task_id?: number | null
  name: string
  template_type: string
  file_type: string
  source: string
  version: string
  description: string
  fields: Record<string, unknown>[]
  related_rules: Record<string, unknown>[]
  status: string
  download_url: string
}

export interface TaskAsset {
  id: number
  task_id?: number | null
  asset_type: string
  original_name: string
  file_type: string
  content_type: string
  size: number
  description: string
  download_url: string
}

export interface ApprovalTask {
  id: number
  title: string
  description: string
  category: string
  status: string
  start_at?: string | null
  end_at?: string | null
  output_format: string
  ai_features: Record<string, boolean>
  review_policy: ReviewPolicy
  creation_source: 'scene' | 'history' | 'custom'
  scene_template_version_id?: number | null
  copied_from_task_id?: number | null
  parameter_values: Record<string, unknown>
  current_task_version_id?: number | null
  fields: TaskField[]
  rules: TaskRule[]
  materials: MaterialRequirement[]
  templates: Omit<TemplateLibraryItem, 'id' | 'task_id'>[]
  assets: TaskAsset[]
  submission_count: number
  pending_count: number
  manual_review_count: number
  created_at?: string | null
  updated_at?: string | null
  published_at?: string | null
}

export interface Submission {
  id: number
  task_id: number
  task_version_id?: number | null
  student_id?: number | null
  title: string
  status: string
  current_round: number
  form_payload: Record<string, unknown>
  files: Record<string, unknown>[]
  review_comment: string
  reviewed_at?: string | null
}

export interface SubmissionArchiveItem {
  submission: Submission
  student?: UserProfile | null
  task?: ApprovalTask | null
  latest_version?: SubmissionVersion | null
  latest_review?: ReviewResult | null
  latest_admin_review?: AdminReviewResult | null
  first_submitted_at?: string | null
  latest_submitted_at?: string | null
  needs_manual_review: boolean
}

export interface SubmissionVersionArchive {
  version: SubmissionVersion
  review?: ReviewResult | null
  admin_review?: AdminReviewResult | null
}

export interface SubmissionDossier {
  submission: Submission
  task: ApprovalTask
  student?: UserProfile | null
  versions: SubmissionVersionArchive[]
  revision_rounds: RevisionRound[]
  latest_review?: ReviewResult | null
  latest_admin_review?: AdminReviewResult | null
  needs_manual_review: boolean
}

export interface EvidenceItem {
  field_key: string
  source_file: string
  page?: number | null
  text: string
  confidence: number
}

export interface ReviewResult {
  submission_id: number
  version_id?: number | null
  version_no?: number | null
  status: string
  risk_level: string
  route: string
  extracted_fields: Record<string, unknown>
  missing_fields: string[]
  missing_materials: string[]
  template_errors: string[]
  inconsistent_fields: Record<string, unknown>[]
  risk_items: string[]
  suggestions: string[]
  evidence: EvidenceItem[]
  confidence: number
  findings: ReviewFinding[]
}

export interface AdminReviewResult {
  submission_id: number
  version_id?: number | null
  version_no?: number | null
  decision: string
  comment: string
  ai_status: string
  ai_risk_level: string
  ai_confidence: number
  ai_human_consistent: boolean
  reviewed_at?: string | null
}

export interface ReviewFinding {
  id?: number | null
  finding_type: string
  description: string
  file_name: string
  asset_id?: number | null
  page?: number | null
  field_key: string
  rule_basis: string
  evidence_text: string
  risk_level: string
  suggestion: string
  status: string
}

export interface SubmissionVersion {
  id: number
  submission_id: number
  version_no: number
  title: string
  status: string
  form_payload: Record<string, unknown>
  files: Record<string, unknown>[]
  change_summary: string[]
  created_at: string
}

export interface RevisionRound {
  submission_id: number
  round_no: number
  status: string
  findings: Record<string, unknown>[]
  suggestions: string[]
  fixed_items: string[]
}

export interface DashboardMetric {
  label: string
  value: string
  trend: string
}

export interface DashboardResponse {
  metrics: DashboardMetric[]
  tasks: ApprovalTask[]
  submissions: Submission[]
  alerts: string[]
}

export interface SceneTemplateVersion {
  id: number
  scene_template_id: number
  display_name: string
  academic_year_label?: string | null
  parameter_schema: TaskParameterSchema[]
  created_at: string
  effective_from?: string | null
  effective_to?: string | null
  is_active: boolean
  specification_summary?: {
    materials?: Record<string, unknown>[]
    fields?: Record<string, unknown>[]
    rules?: string[]
  }
}

export interface SceneTemplate {
  id: number
  name: string
  description: string
  scene_key: string
  scope: string
  status: string
  category: string
  versions: SceneTemplateVersion[]
}

export interface TaskParameterSchema {
  key: string
  label: string
  data_type: 'date' | 'date_range' | 'integer' | 'decimal' | 'enum' | 'enum_mapping' | 'boolean' | 'string' | string
  required?: boolean
  default_value?: unknown
  description?: string
  validation?: Record<string, unknown>
  options?: string[]
  applicant_visible?: boolean
}

export interface PublishCheckResponse {
  can_publish: boolean
  blocking_errors: string[]
  warnings: string[]
  suggestions: string[]
  missing_parameters: string[]
  confirmed_rules_count: number
  applicant_visible_requirements: Record<string, unknown>[]
}

export interface TaskVersionResponse {
  id: number
  task_id: number
  version_no: number
  snapshot: Record<string, unknown>
  published_at: string
}

export interface ApplicantRequirements {
  task_id: number
  task_version_id: number
  title: string
  description: string
  required_materials: Record<string, unknown>[]
  optional_materials: Record<string, unknown>[]
  fields: Record<string, unknown>[]
  templates: Record<string, unknown>[]
  public_parameters: Record<string, unknown>[]
  public_rules: string[]
}
