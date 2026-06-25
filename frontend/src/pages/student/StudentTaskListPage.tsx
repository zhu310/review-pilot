import { Button, Card, List, Space, Tag, Typography } from 'antd'
import { Link, useNavigate } from 'react-router-dom'
import { useEffect, useMemo, useState } from 'react'
import { getStudentDashboard } from '../../api/dashboard'
import { PageTitle } from '../../components/common/PageTitle'
import { canRevise, statusTag, terminalSubmissionStatuses } from '../../constants/status'
import { useAuth } from '../../auth'
import type { ApprovalTask, Submission } from '../../types'

const { Paragraph, Text } = Typography

export function StudentTaskListPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [tasks, setTasks] = useState<ApprovalTask[]>([])
  const [submissions, setSubmissions] = useState<Submission[]>([])

  useEffect(() => {
    getStudentDashboard(user.id).then(({ data }) => {
      setTasks(data.tasks)
      setSubmissions(data.submissions)
    })
  }, [user.id])

  const submissionByTask = useMemo(() => new Map(submissions.map((item) => [item.task_id, item])), [submissions])

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="可申请任务" description="仅显示已发布任务，操作按钮按后端申请状态决定。" />
      <Card className="content-card">
        <List
          dataSource={tasks}
          renderItem={(task) => {
            const submission = submissionByTask.get(task.id)
            const status = submission?.status
            const final = status && terminalSubmissionStatuses.includes(status)
            return (
              <List.Item actions={[
                submission ? <Link to={`/student/applications/${submission.id}`}>{canRevise(status) ? '查看补正要求' : final ? '查看结果' : '查看进度'}</Link> : <Button type="primary" onClick={() => navigate(`/student/tasks/${task.id}`)}>立即申请</Button>,
              ]}>
                <List.Item.Meta
                  title={<Space><Text strong>{task.title}</Text>{status ? statusTag(status) : <Tag color="green">可申请</Tag>}</Space>}
                  description={<Paragraph type="secondary">{task.description || `截止 ${task.end_at || '-'}`}</Paragraph>}
                />
              </List.Item>
            )
          }}
        />
      </Card>
    </Space>
  )
}
