import { Alert, Card, Descriptions, Space, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Link, useParams } from 'react-router-dom'
import { useCallback, useState } from 'react'
import { listTaskSubmissions } from '../../../api/applications'
import { getTask } from '../../../api/tasks'
import { PageTitle } from '../../../components/common/PageTitle'
import { statusLabel, statusTag } from '../../../constants/status'
import { useAutoRefreshOnFocus } from '../../../hooks/useAutoRefreshOnFocus'
import type { ApprovalTask, SubmissionArchiveItem } from '../../../types'

const { Text } = Typography

export function TaskDetailPage() {
  const { taskId = '' } = useParams()
  const [task, setTask] = useState<ApprovalTask | null>(null)
  const [items, setItems] = useState<SubmissionArchiveItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      setError('')
      const [taskRes, submissionsRes] = await Promise.all([
        getTask(Number(taskId)),
        listTaskSubmissions(Number(taskId)),
      ])
      setTask(taskRes.data)
      setItems(submissionsRes.data)
    } catch {
      setError('任务详情加载失败，请重新登录或稍后重试。')
    } finally {
      setLoading(false)
    }
  }, [taskId])

  useAutoRefreshOnFocus(load)

  const columns: ColumnsType<SubmissionArchiveItem> = [
    {
      title: '申请人',
      sorter: (a, b) => String(a.student?.name || a.submission.student_id || '').localeCompare(String(b.student?.name || b.submission.student_id || '')),
      render: (_, row) => row.student?.name || row.submission.student_id || '-',
    },
    {
      title: '当前状态',
      filters: ['submitted', 'resubmitted', 'ai_reviewing', 'need_revision', 'ready_for_review', 'approved', 'auto_approved', 'rejected', 'archived'].map((status) => ({ text: statusLabel(status), value: status })),
      onFilter: (value, row) => row.submission.status === value,
      sorter: (a, b) => a.submission.status.localeCompare(b.submission.status),
      render: (_, row) => statusTag(row.submission.status),
    },
    { title: '当前轮次', render: (_, row) => `第 ${row.submission.current_round} 轮` },
    { title: '首次提交时间', sorter: (a, b) => String(a.first_submitted_at || '').localeCompare(String(b.first_submitted_at || '')), render: (_, row) => row.first_submitted_at || '-' },
    { title: '最新提交时间', defaultSortOrder: 'descend', sorter: (a, b) => String(a.latest_submitted_at || '').localeCompare(String(b.latest_submitted_at || '')), render: (_, row) => row.latest_submitted_at || '-' },
    { title: '最新 AI 结果', render: (_, row) => row.latest_review ? `${statusLabel(row.latest_review.status)} / ${row.latest_review.risk_level}` : '-' },
    { title: '最新人工结果', render: (_, row) => row.latest_admin_review ? `${statusLabel(row.latest_admin_review.decision)}：${row.latest_admin_review.comment || '-'}` : '未进入人工审批' },
    { title: '是否待办', render: (_, row) => row.needs_manual_review ? <Tag color="purple">待人工处理</Tag> : <Tag>否</Tag> },
    { title: '操作', render: (_, row) => <Link to={`/admin/tasks/${taskId}/applications/${row.submission.id}`}>查看</Link> },
  ]

  if (error) {
    return (
      <Space direction="vertical" size={16} className="page-stack">
        <PageTitle title="任务详情" description="加载失败" />
        <Card className="content-card"><Alert showIcon type="error" message={error} /></Card>
      </Space>
    )
  }

  if (!task) return null

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title={task.title} description="查看当前任务下的用户申请与处理状态。" />
      <Card className="content-card">
        <Descriptions column={4} size="small">
          <Descriptions.Item label="状态"><Tag color="green">{task.status === 'published' ? '已发布' : task.status}</Tag></Descriptions.Item>
          <Descriptions.Item label="任务版本">{task.current_task_version_id || '-'}</Descriptions.Item>
          <Descriptions.Item label="申请人数">{task.submission_count}</Descriptions.Item>
          <Descriptions.Item label="申请时间">{task.start_at || '-'} 至 {task.end_at || '-'}</Descriptions.Item>
          <Descriptions.Item label="待人工审批">{task.manual_review_count}</Descriptions.Item>
          <Descriptions.Item label="待处理">{task.pending_count}</Descriptions.Item>
          <Descriptions.Item label="任务说明" span={4}>{task.description || <Text type="secondary">-</Text>}</Descriptions.Item>
        </Descriptions>
      </Card>
      <Card title="用户申请" className="content-card">
        <Table rowKey={(row) => row.submission.id} columns={columns} dataSource={items} loading={loading} locale={{ emptyText: '暂无学生提交' }} />
      </Card>
    </Space>
  )
}
