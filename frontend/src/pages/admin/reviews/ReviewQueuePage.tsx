import { Card, Space, Table } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Link, useOutletContext } from 'react-router-dom'
import { useCallback, useState } from 'react'
import { listSubmissionArchive } from '../../../api/applications'
import { PageTitle } from '../../../components/common/PageTitle'
import { manualReviewCountStatuses, statusLabel, statusTag } from '../../../constants/status'
import { useAutoRefreshOnFocus } from '../../../hooks/useAutoRefreshOnFocus'
import type { DashboardResponse, SubmissionArchiveItem } from '../../../types'

export function ReviewQueuePage() {
  const { manualCount, refreshDashboard } = useOutletContext<{ dashboard: DashboardResponse | null; manualCount: number; refreshDashboard: () => void }>()
  const [items, setItems] = useState<SubmissionArchiveItem[]>([])
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const { data } = await listSubmissionArchive()
      setItems(data.filter((item) => manualReviewCountStatuses.includes(item.submission.status)))
      await refreshDashboard()
    } finally {
      setLoading(false)
    }
  }, [refreshDashboard])

  useAutoRefreshOnFocus(load)

  const columns: ColumnsType<SubmissionArchiveItem> = [
    { title: '申请人', render: (_, row) => row.student?.name || row.submission.student_id || '-' },
    { title: '任务名称', render: (_, row) => row.task?.title || row.submission.task_id },
    { title: '当前版本', render: (_, row) => `第 ${row.submission.current_round} 轮` },
    { title: '最新提交时间', sorter: (a, b) => String(a.latest_submitted_at || '').localeCompare(String(b.latest_submitted_at || '')), render: (_, row) => row.latest_submitted_at || '-' },
    { title: 'AI 审批摘要', render: (_, row) => row.latest_review ? `${statusLabel(row.latest_review.status)} / ${row.latest_review.risk_level} / 问题 ${row.latest_review.findings.length}` : '-' },
    { title: '当前状态', render: (_, row) => statusTag(row.submission.status) },
    { title: '操作', render: (_, row) => <Link to={`/admin/reviews/${row.submission.id}`}>进入审批</Link> },
  ]

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title={`人工审批队列（${manualCount}）`} description="按当前项目真实待办口径展示进入人工处理的申请。" />
      <Card className="content-card"><Table rowKey={(row) => row.submission.id} columns={columns} dataSource={items} loading={loading} /></Card>
    </Space>
  )
}
