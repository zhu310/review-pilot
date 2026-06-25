import { Alert, Button, Card, Descriptions, List, Modal, Space, Typography } from 'antd'
import { useCallback, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { getReview, getSubmission, getSubmissionVersions } from '../../api/applications'
import { getStudentDashboard } from '../../api/dashboard'
import { getTask } from '../../api/tasks'
import { ApplicationForm } from '../../components/applications/ApplicationForm'
import { PageTitle } from '../../components/common/PageTitle'
import { canRevise, statusLabel, statusTag } from '../../constants/status'
import { useAuth } from '../../auth'
import { useAutoRefreshOnFocus } from '../../hooks/useAutoRefreshOnFocus'
import { useUnsavedChangesGuard } from '../../hooks/useUnsavedChangesGuard'
import type { ApprovalTask, ReviewResult, Submission, SubmissionVersion } from '../../types'

const { Text } = Typography

export function ApplicationRevisionPage() {
  const { submissionId = '' } = useParams()
  const navigate = useNavigate()
  const { user } = useAuth()
  const [submission, setSubmission] = useState<Submission | null>(null)
  const [task, setTask] = useState<ApprovalTask | null>(null)
  const [tasks, setTasks] = useState<ApprovalTask[]>([])
  const [review, setReview] = useState<ReviewResult | null>(null)
  const [latestVersion, setLatestVersion] = useState<SubmissionVersion | null>(null)
  const [dirty, setDirty] = useState(false)
  const [error, setError] = useState('')
  useUnsavedChangesGuard(dirty)

  const fetchLatest = useCallback(async () => {
    const { data } = await getSubmission(Number(submissionId))
    const [taskRes, dashboardRes, versionsRes, reviewRes] = await Promise.allSettled([
      getTask(data.task_id),
      getStudentDashboard(user.id),
      getSubmissionVersions(data.id),
      getReview(data.id),
    ])
    const nextTask = taskRes.status === 'fulfilled' ? taskRes.value.data : null
    const nextTasks = dashboardRes.status === 'fulfilled' ? dashboardRes.value.data.tasks : []
    const nextVersion = versionsRes.status === 'fulfilled' ? versionsRes.value.data[versionsRes.value.data.length - 1] || null : null
    const nextReview = reviewRes.status === 'fulfilled' ? reviewRes.value.data : null
    return { submission: data, task: nextTask, tasks: nextTasks, latestVersion: nextVersion, review: nextReview }
  }, [submissionId, user.id])

  const load = useCallback(async () => {
    try {
      setError('')
      const latest = await fetchLatest()
      setSubmission(latest.submission)
      if (latest.task) setTask(latest.task)
      if (latest.tasks.length) setTasks(latest.tasks)
      setLatestVersion(latest.latestVersion)
      setReview(latest.review)
    } catch {
      setError('补正页面加载失败，请重新登录或稍后重试。')
    }
  }, [fetchLatest])

  const refreshAfterSubmit = async (fallback: Submission) => {
    try {
      const latest = await fetchLatest()
      setSubmission(latest.submission)
      if (latest.task) setTask(latest.task)
      if (latest.tasks.length) setTasks(latest.tasks)
      setLatestVersion(latest.latestVersion)
      setReview(latest.review)
      return latest
    } catch {
      setSubmission(fallback)
      return { submission: fallback, task, tasks, latestVersion, review }
    }
  }

  useAutoRefreshOnFocus(load)

  const handleDone = async (next: Submission) => {
    setDirty(false)
    const latest = await refreshAfterSubmit(next)
    const current = latest.submission
    if (current.status === 'need_revision') {
      Modal.warning({
        title: 'AI 审批意见已给出',
        content: '本轮提交仍需修改。页面已显示新一轮 AI 审批结果，请根据意见继续修改并再次提交。',
      })
      return
    }
    if (current.status === 'ready_for_review') {
      Modal.info({
        title: '提交成功',
        content: 'AI 初审已通过，当前任务还需要人工最终审批。请等待管理员处理，当前页面不能再次提交。',
      })
      return
    }
    if (current.status === 'auto_approved' || current.status === 'approved') {
      Modal.success({
        title: '提交成功',
        content: current.status === 'auto_approved' ? 'AI 审批已通过，系统已自动完成申请。当前页面不能再次修改提交。' : '申请已审批通过，流程已完成。当前页面不能再次修改提交。',
      })
      return
    }
    Modal.info({
      title: '提交成功',
      content: `当前状态：${statusLabel(current.status)}。`,
    })
  }

  if (error) {
    return (
      <Space direction="vertical" size={16} className="page-stack">
        <PageTitle title="补正申请" description="加载失败" />
        <Alert showIcon type="error" message={error} />
      </Space>
    )
  }

  if (!submission) return null

  const editable = canRevise(submission.status)
  const latestFindings = review?.findings || []
  const latestSuggestions = review?.suggestions || []
  const latestIssues = [
    ...latestFindings.map((item) => item.suggestion || item.description).filter(Boolean),
    ...latestSuggestions,
  ]

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="补正申请" description={editable ? '根据上一轮 AI 审批意见修改上一轮内容，提交后将在本页显示新一轮 AI 审批结果。' : '本次补正已提交，当前状态不允许再次修改提交。'} />
      {!editable && (
        <Alert
          showIcon
          type={submission.status === 'ready_for_review' ? 'info' : 'success'}
          message={`当前状态为 ${statusLabel(submission.status)}，不能继续修改或提交。`}
          action={<Button onClick={() => navigate(`/student/applications/${submission.id}`)}>查看详情</Button>}
        />
      )}
      <Card title="最新 AI 审批结果" className="content-card">
        {review ? (
          <Space direction="vertical" size={12} className="page-stack">
            <Descriptions column={4} size="small">
              <Descriptions.Item label="审批状态">{statusTag(review.status)}</Descriptions.Item>
              <Descriptions.Item label="风险等级">{review.risk_level}</Descriptions.Item>
              <Descriptions.Item label="处理路径">{review.route}</Descriptions.Item>
              <Descriptions.Item label="置信度">{review.confidence}</Descriptions.Item>
              <Descriptions.Item label="对应轮次">第 {review.version_no || submission.current_round} 轮</Descriptions.Item>
              <Descriptions.Item label="当前申请状态">{statusTag(submission.status)}</Descriptions.Item>
            </Descriptions>
            <List
              header={<Text strong>{editable ? '请按以下意见继续修改' : '本轮处理意见'}</Text>}
              dataSource={latestIssues}
              locale={{ emptyText: review.status === 'need_revision' ? '暂无结构化问题，请按页面提示继续补正。' : 'AI 初审未发现需要继续补正的问题。' }}
              renderItem={(item) => <List.Item>{item}</List.Item>}
            />
          </Space>
        ) : (
          <Alert showIcon type="info" message="暂未获取到本轮 AI 审批结果。" />
        )}
      </Card>
      <ApplicationForm
        user={user}
        tasks={tasks}
        task={task}
        submission={submission}
        latestVersion={latestVersion}
        disabled={!editable}
        onDirtyChange={setDirty}
        onDone={handleDone}
      />
    </Space>
  )
}
