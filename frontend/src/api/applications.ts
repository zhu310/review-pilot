import api from '../api'
import type { AdminReviewResult, ReviewResult, RevisionRound, Submission, SubmissionArchiveItem, SubmissionDossier, SubmissionVersion, TaskAsset } from '../types'

export function listSubmissions() {
  return api.get<Submission[]>('/submissions')
}

export function listSubmissionArchive() {
  return api.get<SubmissionArchiveItem[]>('/submissions/archive')
}

export function listTaskSubmissions(taskId: number) {
  return api.get<SubmissionArchiveItem[]>(`/tasks/${taskId}/submissions`)
}

export function getSubmission(submissionId: number) {
  return api.get<Submission>(`/submissions/${submissionId}`)
}

export function getSubmissionDossier(submissionId: number) {
  return api.get<SubmissionDossier>(`/submissions/${submissionId}/dossier`)
}

export function getReview(submissionId: number) {
  return api.get<ReviewResult>(`/submissions/${submissionId}/review`)
}

export function getVersionReview(submissionId: number, versionNo: number) {
  return api.get<ReviewResult>(`/submissions/${submissionId}/versions/${versionNo}/review`)
}

export function getVersionAdminReview(submissionId: number, versionNo: number) {
  return api.get<AdminReviewResult>(`/submissions/${submissionId}/versions/${versionNo}/admin-review`)
}

export function getRevisionRounds(submissionId: number) {
  return api.get<RevisionRound[]>(`/submissions/${submissionId}/revision-rounds`)
}

export function getSubmissionVersions(submissionId: number) {
  return api.get<SubmissionVersion[]>(`/submissions/${submissionId}/versions`)
}

export function submitApplication(taskId: number, payload: { title: string; form_payload: Record<string, unknown>; files: Record<string, unknown>[] }) {
  return api.post<Submission>(`/tasks/${taskId}/submissions`, payload)
}

export function resubmitApplication(submissionId: number, payload: { title: string; form_payload: Record<string, unknown>; files: Record<string, unknown>[] }) {
  return api.post<Submission>(`/submissions/${submissionId}/resubmit`, payload)
}

export function adminReview(submissionId: number, payload: { decision: 'approved' | 'rejected' | 'need_revision'; comment?: string; modified_findings?: Record<string, unknown>[] }) {
  return api.post<AdminReviewResult>(`/submissions/${submissionId}/admin-review`, payload)
}

export function uploadAsset(file: File, assetType: string, description?: string) {
  const formData = new FormData()
  formData.append('asset_type', assetType)
  formData.append('description', description || '任务相关文件')
  formData.append('file', file)
  return api.post<TaskAsset>('/assets', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
}
