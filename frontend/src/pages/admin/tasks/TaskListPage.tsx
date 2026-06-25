import { Button, Card, Space, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Link } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { PageTitle } from '../../../components/common/PageTitle'
import { listTasks } from '../../../api/tasks'
import { statusLabel } from '../../../constants/status'
import type { ApprovalTask } from '../../../types'

const { Text } = Typography

export function TaskListPage() {
  const [tasks, setTasks] = useState<ApprovalTask[]>([])
  const [loading, setLoading] = useState(false)
  const load = async () => {
    setLoading(true)
    try {
      const { data } = await listTasks()
      setTasks(data.filter((task) => task.status === 'published'))
    } finally {
      setLoading(false)
    }
  }
  useEffect(() => { load() }, [])

  const columns: ColumnsType<ApprovalTask> = [
    { title: '任务名称', dataIndex: 'title', render: (value, row) => <Link to={`/admin/tasks/${row.id}`}>{value}</Link> },
    { title: '创建来源', dataIndex: 'creation_source', render: (value) => <Tag>{value}</Tag> },
    { title: '状态', dataIndex: 'status', render: (value) => <Tag color={value === 'published' ? 'green' : 'default'}>{statusLabel(value)}</Tag> },
    { title: '场景/版本', render: (_, row) => row.scene_template_version_id || row.current_task_version_id || <Text type="secondary">-</Text> },
    { title: '创建时间', dataIndex: 'created_at', render: (value) => value || '-' },
    { title: '发布时间', dataIndex: 'published_at', render: (value) => value || '-' },
    { title: '申请用户数', dataIndex: 'submission_count' },
    { title: '待人工审批', dataIndex: 'manual_review_count' },
    { title: '待处理', dataIndex: 'pending_count' },
    { title: '申请截止', render: (_, row) => row.end_at || <Text type="secondary">-</Text> },
    {
      title: '操作',
      render: (_, row) => (
        <Space>
          <Link to={`/admin/tasks/${row.id}`}>查看</Link>
        </Space>
      ),
    },
  ]

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="任务管理" description="查看已发布任务及对应用户申请。" extra={<Link to="/admin/tasks/new"><Button type="primary">新建任务</Button></Link>} />
      <Card className="content-card">
        <Table rowKey="id" columns={columns} dataSource={tasks} loading={loading} locale={{ emptyText: '暂无已发布任务' }} />
      </Card>
    </Space>
  )
}
