import { Tag } from 'antd'

export const terminalSubmissionStatuses = ['approved', 'rejected', 'auto_approved', 'archived']
export const approvedSubmissionStatuses = ['approved', 'auto_approved']
export const manualReviewCountStatuses = ['ready_for_review']
export const manualReviewActionStatuses = ['ready_for_review']
export const pendingSubmissionStatuses = ['submitted', 'resubmitted', 'ai_reviewing']
export const humanWaitingStatuses = ['ready_for_review', 'under_review']

export const statusMap: Record<string, { label: string; color: string }> = {
  submitted: { label: '已提交', color: 'blue' },
  ai_reviewing: { label: 'AI 审核中', color: 'blue' },
  need_revision: { label: '待补正', color: 'orange' },
  resubmitted: { label: '已重提', color: 'cyan' },
  ready_for_review: { label: '等待人工审核', color: 'purple' },
  under_review: { label: '人工审核中', color: 'purple' },
  auto_approved: { label: '系统自动审批通过', color: 'green' },
  approved: { label: '审批通过', color: 'green' },
  rejected: { label: '已驳回', color: 'red' },
  archived: { label: '已归档', color: 'default' },
}

export const policyMap: Record<string, string> = {
  calibration: '校准期',
  assisted_review: '辅助复核',
  auto_review: '自动审批',
  suspended: '暂停自动审批',
}

export function statusLabel(status: string) {
  return statusMap[status]?.label || status
}

export function statusTag(status: string) {
  const item = statusMap[status] || { label: status, color: 'default' }
  return <Tag color={item.color}>{item.label}</Tag>
}

export function canSubmitNew(status?: string) {
  if (!status) return true
  return !terminalSubmissionStatuses.includes(status) && status !== 'need_revision'
}

export function canRevise(status?: string) {
  return status === 'need_revision'
}
