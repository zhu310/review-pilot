import { Alert, Button, Card, List, Modal, Space, message } from 'antd'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { getPublishCheck, getTask, publishTask } from '../../../api/tasks'
import { PageTitle } from '../../../components/common/PageTitle'
import type { ApprovalTask, PublishCheckResponse } from '../../../types'

export function TaskPublishPage() {
  const { taskId = '' } = useParams()
  const navigate = useNavigate()
  const [task, setTask] = useState<ApprovalTask | null>(null)
  const [check, setCheck] = useState<PublishCheckResponse | null>(null)
  const [error, setError] = useState('')

  const load = async () => {
    try {
      setError('')
      const [taskRes, checkRes] = await Promise.all([getTask(Number(taskId)), getPublishCheck(Number(taskId))])
      setTask(taskRes.data)
      setCheck(checkRes.data)
    } catch {
      setError('发布前建议加载失败，请重新登录或稍后重试。')
    }
  }
  useEffect(() => { load() }, [taskId])

  const publish = () => {
    Modal.confirm({
      title: '确认发布任务',
      content: '发布后会生成不可变 TaskVersion，申请人将按发布快照看到要求。',
      okText: '确认发布',
      cancelText: '取消',
      onOk: async () => {
        await publishTask(Number(taskId))
        message.success('任务已发布')
        navigate('/admin/tasks')
      },
    })
  }

  if (error) {
    return (
      <Space direction="vertical" size={16} className="page-stack">
        <PageTitle title="发布前建议" description="加载失败" />
        <Card className="content-card"><Alert showIcon type="error" message={error} /></Card>
      </Space>
    )
  }

  if (!task || !check) return null

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="发布前建议" description={task.title} extra={<Button type="primary" onClick={publish}>发布</Button>} />
      <Card className="content-card">
        <Alert showIcon type="info" message="以下内容仅作为发布前建议，不会强制阻止发布。随着任务样本增加，系统会继续优化这些提示。" />
      </Card>
      <Card title="重点建议" className="content-card">
        <List dataSource={check.suggestions} locale={{ emptyText: '暂无重点建议' }} renderItem={(item) => <List.Item>{item}</List.Item>} />
      </Card>
      <Card title="可补充参数" className="content-card">
        <List dataSource={check.missing_parameters} locale={{ emptyText: '无缺失参数' }} renderItem={(item) => <List.Item>{item} <Link to={`/admin/tasks/${task.id}/edit?step=basic`}>返回编辑</Link></List.Item>} />
      </Card>
      <Card title="警告与建议" className="content-card">
        <List dataSource={check.warnings} locale={{ emptyText: '暂无警告' }} renderItem={(item) => <List.Item>{item}</List.Item>} />
      </Card>
      <Card title="申请人可见要求" className="content-card">
        <List dataSource={check.applicant_visible_requirements} locale={{ emptyText: '暂无公开要求' }} renderItem={(item) => <List.Item>{String(item.message || item.name || '-')}</List.Item>} />
      </Card>
    </Space>
  )
}
