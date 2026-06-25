import api from '../api'
import type {
  ApplicantRequirements,
  ApprovalTask,
  MaterialRequirement,
  PublishCheckResponse,
  SceneTemplate,
  TaskField,
  TaskRule,
  TaskVersionResponse,
} from '../types'

export function listTasks() {
  return api.get<ApprovalTask[]>('/tasks')
}

export function getTask(taskId: number) {
  return api.get<ApprovalTask>(`/tasks/${taskId}`)
}

export function updateTask(taskId: number, payload: Partial<Pick<ApprovalTask, 'title' | 'description' | 'start_at' | 'end_at' | 'status' | 'parameter_values'>>) {
  return api.patch<ApprovalTask>(`/tasks/${taskId}`, payload)
}

export function createCustomTask(payload: {
  title: string
  description?: string
  category?: string
  fields?: unknown[]
  materials?: unknown[]
  rules?: unknown[]
}) {
  return api.post<ApprovalTask>('/tasks', { status: 'draft', ...payload })
}

export function listSceneTemplates() {
  return api.get<SceneTemplate[]>('/scene-templates')
}

export function createTaskFromScene(payload: { scene_template_version_id: number; title?: string; description?: string }) {
  return api.post<ApprovalTask>('/tasks/from-scene', payload)
}

export function copyTask(payload: { source_task_id: number; title?: string; description?: string }) {
  return api.post<ApprovalTask>('/tasks/copy', payload)
}

export function getPublishCheck(taskId: number) {
  return api.get<PublishCheckResponse>(`/tasks/${taskId}/publish-check`)
}

export function publishTask(taskId: number) {
  return api.post<TaskVersionResponse>(`/tasks/${taskId}/publish`)
}

export function getApplicantRequirements(taskId: number) {
  return api.get<ApplicantRequirements>(`/tasks/${taskId}/applicant-requirements`)
}

export function createMaterial(taskId: number, payload: Omit<MaterialRequirement, 'id'>) {
  return api.post<ApprovalTask>(`/tasks/${taskId}/materials`, payload)
}

export function updateMaterial(taskId: number, materialId: number, payload: Omit<MaterialRequirement, 'id'>) {
  return api.patch<ApprovalTask>(`/tasks/${taskId}/materials/${materialId}`, payload)
}

export function deleteMaterial(taskId: number, materialId: number) {
  return api.delete<ApprovalTask>(`/tasks/${taskId}/materials/${materialId}`)
}

export function deleteTask(taskId: number) {
  return api.delete<{ deleted: boolean; id: number }>(`/tasks/${taskId}`)
}

export function createField(taskId: number, payload: TaskField) {
  return api.post<ApprovalTask>(`/tasks/${taskId}/fields`, payload)
}

export function updateField(taskId: number, fieldKey: string, payload: Partial<TaskField>) {
  return api.patch<ApprovalTask>(`/tasks/${taskId}/fields/${fieldKey}`, payload)
}

export function deleteField(taskId: number, fieldKey: string) {
  return api.delete<ApprovalTask>(`/tasks/${taskId}/fields/${fieldKey}`)
}

export function updateRule(taskId: number, ruleId: number, payload: Partial<TaskRule>) {
  return api.patch<ApprovalTask>(`/tasks/${taskId}/rules/${ruleId}`, payload)
}

export function confirmRule(taskId: number, ruleId: number) {
  return api.post<ApprovalTask>(`/tasks/${taskId}/rules/${ruleId}/confirm`)
}

export function ignoreRule(taskId: number, ruleId: number) {
  return api.post<ApprovalTask>(`/tasks/${taskId}/rules/${ruleId}/ignore`)
}
