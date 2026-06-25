import api from '../api'
import type { DashboardResponse } from '../types'

export function getAdminDashboard() {
  return api.get<DashboardResponse>('/dashboard/admin')
}

export function getStudentDashboard(studentId: number) {
  return api.get<DashboardResponse>(`/dashboard/student?student_id=${studentId}`)
}
