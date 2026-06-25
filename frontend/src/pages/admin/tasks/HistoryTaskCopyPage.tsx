import { Alert, Button, Card, Space, Table, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { copyTask, listTasks } from '../../../api/tasks'
import { PageTitle } from '../../../components/common/PageTitle'
import type { ApprovalTask } from '../../../types'

const { Text } = Typography

export function HistoryTaskCopyPage() {
  const navigate = useNavigate()
  const [tasks, setTasks] = useState<ApprovalTask[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    listTasks().then(({ data }) => setTasks(data.filter((task) => task.status === 'published')))
  }, [])

  const copy = async (task: ApprovalTask) => {
    setLoading(true)
    try {
      const { data } = await copyTask({ source_task_id: task.id })
      message.success('任务已创建，请继续配置')
      navigate(`/admin/tasks/${data.id}/edit`)
    } finally {
      setLoading(false)
    }
  }

  const columns: ColumnsType<ApprovalTask> = [
    { title: '任务名称', dataIndex: 'title' },
    { title: '发布时间或适用时间', render: (_, row) => row.end_at || '-' },
    { title: '创建来源', dataIndex: 'creation_source', render: (value) => <Tag>{value}</Tag> },
    { title: '使用场景', render: (_, row) => row.scene_template_version_id || '-' },
    { title: '操作', render: (_, row) => <Button loading={loading} onClick={() => copy(row)}>创建任务</Button> },
  ]

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="复制历史任务" description="只展示已发布任务，点击创建任务后进入草稿箱并重新确认时效性参数。" />
      <Alert showIcon type="warning" message="日期、截止时间、学年等参数需要重新确认；复制后不会直接发布。" />
      <Card className="content-card">
        <Table rowKey="id" columns={columns} dataSource={tasks} />
        {!tasks.length && <Text type="secondary">暂无可复制的已发布任务。</Text>}
      </Card>
    </Space>
  )
}
