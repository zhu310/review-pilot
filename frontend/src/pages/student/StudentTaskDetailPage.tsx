import { Button, Card, Descriptions, List, Space, Tag, Typography } from 'antd'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { getStudentDashboard } from '../../api/dashboard'
import { getApplicantRequirements, getTask } from '../../api/tasks'
import { ApplicationForm } from '../../components/applications/ApplicationForm'
import { PageTitle } from '../../components/common/PageTitle'
import { downloadFile } from '../../utils/files'
import { useAuth } from '../../auth'
import type { ApplicantRequirements, ApprovalTask, Submission } from '../../types'

const { Text } = Typography

function text(value: unknown): string {
  if (value === null || value === undefined || value === '') return '-'
  if (Array.isArray(value)) return value.map(text).join('、') || '-'
  if (typeof value === 'object') return Object.values(value as Record<string, unknown>).map(text).filter((item) => item !== '-').join('、') || '-'
  return String(value)
}

export function StudentTaskDetailPage() {
  const { taskId = '' } = useParams()
  const navigate = useNavigate()
  const { user } = useAuth()
  const [task, setTask] = useState<ApprovalTask | null>(null)
  const [tasks, setTasks] = useState<ApprovalTask[]>([])
  const [existing, setExisting] = useState<Submission | null>(null)
  const [requirements, setRequirements] = useState<ApplicantRequirements | null>(null)

  useEffect(() => {
    Promise.all([
      getTask(Number(taskId)),
      getApplicantRequirements(Number(taskId)).catch(() => ({ data: null })),
      getStudentDashboard(user.id),
    ]).then(([taskRes, requirementsRes, dashboardRes]) => {
      setTask(taskRes.data)
      setRequirements(requirementsRes.data)
      setTasks(dashboardRes.data.tasks)
      setExisting(dashboardRes.data.submissions.find((item) => item.task_id === Number(taskId)) || null)
    })
  }, [taskId, user.id])

  if (!task) return null

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title={task.title} description={task.description || '查看任务公开要求并提交材料。'} />
      <Card className="content-card">
        <Descriptions column={2} size="small">
          <Descriptions.Item label="任务说明" span={2}>{requirements?.description || task.description || '-'}</Descriptions.Item>
          <Descriptions.Item label="截止时间">{task.end_at || '-'}</Descriptions.Item>
          <Descriptions.Item label="任务版本">{task.current_task_version_id || '-'}</Descriptions.Item>
        </Descriptions>
      </Card>
      <Card title="材料要求" className="content-card">
        <List
          dataSource={[...(requirements?.required_materials || []), ...(requirements?.optional_materials || [])]}
          locale={{ emptyText: '暂无材料要求' }}
          renderItem={(item) => (
            <List.Item>
              <Space direction="vertical" size={4} className="page-stack">
                <Space wrap>
                  <Text strong>{text(item.name)}</Text>
                  {(requirements?.required_materials || []).includes(item) ? <Tag color="red">必交</Tag> : <Tag>选交</Tag>}
                  {item.requires_template ? <Tag color="blue">需使用模板</Tag> : null}
                </Space>
                <Text type="secondary">{text(item.description)}</Text>
                <Text type="secondary">文件类型：{text(item.accepted_types)}；数量：{text(item.min_count)} - {text(item.max_count)}</Text>
                {item.missing_message ? <Text type="secondary">缺失提示：{text(item.missing_message)}</Text> : null}
              </Space>
            </List.Item>
          )}
        />
      </Card>
      <Card title="填写字段" className="content-card">
        <List
          dataSource={requirements?.fields || []}
          locale={{ emptyText: '暂无字段要求' }}
          renderItem={(item) => (
            <List.Item>
              <Space direction="vertical" size={4} className="page-stack">
                <Space wrap>
                  <Text strong>{text(item.label)}</Text>
                  {item.required ? <Tag color="red">必填</Tag> : <Tag>选填</Tag>}
                </Space>
                <Text type="secondary">{text(item.description)}</Text>
                <Text type="secondary">来源材料：{text(item.source_material || '申请表')}</Text>
              </Space>
            </List.Item>
          )}
        />
      </Card>
      <Card title="公开参数" className="content-card">
        <List
          dataSource={requirements?.public_parameters || []}
          locale={{ emptyText: '暂无公开参数' }}
          renderItem={(item) => <List.Item>{text(item.label)}：{text(item.value || item.description)}</List.Item>}
        />
      </Card>
      <Card title="审核规则" className="content-card">
        <List dataSource={requirements?.public_rules || []} locale={{ emptyText: '暂无公开规则' }} renderItem={(item) => <List.Item>{item}</List.Item>} />
      </Card>
      <Card title="模板下载" className="content-card">
        <Space direction="vertical" className="page-stack">
          <Space wrap>
            {(requirements?.templates || task.templates).map((item) => (
              <Button key={String(item.name)} onClick={() => downloadFile(String(item.download_url || ''), String(item.name || 'template'))}>{text(item.name)} {text(item.version)}</Button>
            ))}
          </Space>
        </Space>
      </Card>
      {existing ? (
        <Card className="content-card"><Text>你已经提交过该任务，请进入申请详情查看状态。</Text> <Button onClick={() => navigate(`/student/applications/${existing.id}`)}>查看申请</Button></Card>
      ) : (
        <ApplicationForm user={user} tasks={tasks} task={task} onDone={(submission) => navigate(`/student/applications/${submission.id}`)} />
      )}
    </Space>
  )
}
