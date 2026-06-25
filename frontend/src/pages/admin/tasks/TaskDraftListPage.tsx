import { Button, Card, Modal, Space, Table, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Link } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { PageTitle } from '../../../components/common/PageTitle'
import { deleteTask, listTasks } from '../../../api/tasks'
import type { ApprovalTask } from '../../../types'

const { Text } = Typography

export function TaskDraftListPage() {
  const [tasks, setTasks] = useState<ApprovalTask[]>([])
  const [loading, setLoading] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      const { data } = await listTasks()
      setTasks(data.filter((task) => task.status === 'draft'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const removeDraft = (task: ApprovalTask) => {
    Modal.confirm({
      title: '删除草稿',
      content: `确认删除“${task.title}”？该操作只影响未发布的任务配置。`,
      okText: '删除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        await deleteTask(task.id)
        message.success('草稿已删除')
        await load()
      },
    })
  }

  const columns: ColumnsType<ApprovalTask> = [
    { title: '草稿名称', dataIndex: 'title', render: (value, row) => <Link to={`/admin/tasks/${row.id}/edit`}>{value}</Link> },
    { title: '创建来源', dataIndex: 'creation_source', render: (value) => <Tag>{value}</Tag> },
    { title: '场景版本', render: (_, row) => row.scene_template_version_id || '-' },
    { title: '材料要求', render: (_, row) => row.materials.length },
    { title: '字段要求', render: (_, row) => row.fields.length },
    { title: '状态', render: () => <Tag>草稿</Tag> },
    {
      title: '操作',
      render: (_, row) => (
        <Space>
          <Link to={`/admin/tasks/${row.id}/edit`}>继续编辑</Link>
          <Link to={`/admin/tasks/${row.id}/publish`}>发布前建议</Link>
          <Button type="link" danger onClick={() => removeDraft(row)}>删除</Button>
        </Space>
      ),
    },
  ]

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle
        title="草稿箱"
        description="保存尚未发布的任务配置，适合继续补充材料、字段和审核要求。"
        extra={<Link to="/admin/tasks/new"><Button type="primary">新建任务</Button></Link>}
      />
      <Card className="content-card">
        <Table rowKey="id" columns={columns} dataSource={tasks} loading={loading} locale={{ emptyText: '暂无草稿任务' }} />
        {!tasks.length && !loading && <Text type="secondary">暂存后的任务会出现在这里。</Text>}
      </Card>
    </Space>
  )
}
