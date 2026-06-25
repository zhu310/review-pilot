import { Card, Space, Table } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Link } from 'react-router-dom'
import { useCallback, useState } from 'react'
import { listSubmissionArchive } from '../../api/applications'
import { PageTitle } from '../../components/common/PageTitle'
import { canRevise, statusLabel, statusTag } from '../../constants/status'
import { useAutoRefreshOnFocus } from '../../hooks/useAutoRefreshOnFocus'
import type { SubmissionArchiveItem } from '../../types'

export function ApplicationListPage() {
  const [items, setItems] = useState<SubmissionArchiveItem[]>([])
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const { data } = await listSubmissionArchive()
      setItems(data)
    } finally {
      setLoading(false)
    }
  }, [])

  useAutoRefreshOnFocus(load)

  const columns: ColumnsType<SubmissionArchiveItem> = [
    { title: '任务名称', render: (_, row) => row.task?.title || row.submission.task_id },
    { title: '当前状态', render: (_, row) => statusTag(row.submission.status) },
    { title: '当前轮次', render: (_, row) => `第 ${row.submission.current_round} 轮` },
    { title: '首次提交时间', render: (_, row) => row.first_submitted_at || '-' },
    { title: '最新提交时间', sorter: (a, b) => String(a.latest_submitted_at || '').localeCompare(String(b.latest_submitted_at || '')), render: (_, row) => row.latest_submitted_at || '-' },
    { title: '最新 AI 结果', render: (_, row) => row.latest_review ? statusLabel(row.latest_review.status) : '-' },
    { title: '最新人工结果', render: (_, row) => row.latest_admin_review ? statusLabel(row.latest_admin_review.decision) : '未进入人工审批' },
    { title: '可执行操作', render: (_, row) => <Space><Link to={`/student/applications/${row.submission.id}`}>查看详情</Link>{canRevise(row.submission.status) && <Link to={`/student/applications/${row.submission.id}/revise`}>去补正</Link>}</Space> },
  ]
  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="我的申请" description="状态和可执行操作来自后端真实状态。" />
      <Card className="content-card"><Table rowKey={(row) => row.submission.id} columns={columns} dataSource={items} loading={loading} /></Card>
    </Space>
  )
}
