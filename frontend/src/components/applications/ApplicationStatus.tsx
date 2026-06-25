import { Alert, Button, Space } from 'antd'
import { Link } from 'react-router-dom'
import { canRevise, statusLabel, statusTag } from '../../constants/status'
import type { Submission } from '../../types'

export function ApplicationStatus({ submission, showActions = true }: { submission: Submission; showActions?: boolean }) {
  const status = submission.status
  const isAutoApproved = status === 'auto_approved'
  const isApproved = status === 'approved'
  const isNeedRevision = status === 'need_revision'
  const isRejected = status === 'rejected'

  return (
    <Alert
      showIcon
      type={isApproved || isAutoApproved ? 'success' : isNeedRevision ? 'warning' : isRejected ? 'error' : 'info'}
      message={<Space>{statusTag(status)}<span>{statusLabel(status)}</span></Space>}
      description={isAutoApproved ? '系统自动审批通过，该申请不能再次提交或补正。' : isApproved ? '审批已通过，该申请不能再次提交或补正。' : submission.review_comment || '页面进入时已从后端获取最新状态。'}
      action={showActions && canRevise(status) ? <Link to={`/student/applications/${submission.id}/revise`}><Button type="primary">去补正</Button></Link> : undefined}
    />
  )
}
