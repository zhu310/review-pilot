import { Alert, Button, Card, Descriptions, List, Modal, Space, Tabs, Tag, Typography, message } from 'antd'
import { DownloadOutlined } from '@ant-design/icons'
import { useMemo, useState } from 'react'
import { adminReview } from '../../api/applications'
import { manualReviewActionStatuses, statusLabel, statusTag } from '../../constants/status'
import type { AdminReviewResult, ApprovalTask, ReviewResult, SubmissionDossier, SubmissionVersionArchive } from '../../types'
import { downloadFile } from '../../utils/files'

const { Text } = Typography

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '-'
  if (Array.isArray(value)) return value.map(displayValue).join('、') || '-'
  if (typeof value === 'object') return Object.values(value as Record<string, unknown>).map(displayValue).filter((item) => item !== '-').join('、') || '-'
  return String(value)
}

function fileDownloadUrl(file: Record<string, unknown>) {
  return String(file.download_url || (file.asset_id ? `/api/assets/${file.asset_id}/download` : ''))
}

function sourceLabel(source?: string) {
  const labels: Record<string, string> = {
    scene_default: '场景默认',
    system_default: '系统默认',
    custom: '管理员配置',
    history: '历史任务',
  }
  return labels[source || ''] || '任务配置'
}

function parameterLabel(key: string) {
  const labels: Record<string, string> = {
    recognition_start_date: '认定开始日期',
    recognition_end_date: '认定结束日期',
    allowed_start_date: '允许开始日期',
    allowed_end_date: '允许结束日期',
    min_internship_days: '最少实习天数',
    requires_reconfirmation: '是否需要重新确认',
    academic_year: '学年',
    semester: '学期',
  }
  return labels[key] || key.replace(/_/g, ' ')
}

function materialCount(material: { min_count?: number; max_count?: number }) {
  const min = material.min_count || 0
  const max = material.max_count || 0
  if (min && max && min === max) return `${min} 份`
  if (min && max) return `${min}-${max} 份`
  if (min) return `至少 ${min} 份`
  if (max) return `最多 ${max} 份`
  return '不限数量'
}

function TaskRequirementsSection({ task }: { task: ApprovalTask }) {
  const materials = task.materials || []
  const fields = task.fields || []
  const rules = (task.rules || []).filter((rule) => rule.enabled && rule.confirmed !== false && rule.decision !== 'ignored')
  const templates = task.templates || []
  const parameters = Object.entries(task.parameter_values || {}).filter(([, value]) => displayValue(value) !== '-')

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <Card title="管理员发布的完整任务要求" className="content-card">
        <Descriptions bordered column={1} size="small">
          <Descriptions.Item label="任务名称">{task.title}</Descriptions.Item>
          <Descriptions.Item label="任务说明">{task.description || '-'}</Descriptions.Item>
          <Descriptions.Item label="任务分类">{task.category || '-'}</Descriptions.Item>
          {(task.start_at || task.end_at) && (
            <Descriptions.Item label="开放时间">{displayValue([task.start_at || '未设置开始时间', task.end_at || '未设置结束时间'])}</Descriptions.Item>
          )}
        </Descriptions>
      </Card>

      <Card title="材料要求" className="content-card">
        <List
          dataSource={materials}
          locale={{ emptyText: '暂无材料要求' }}
          renderItem={(material) => (
            <List.Item>
              <List.Item.Meta
                title={<Space wrap><span>{material.name}</span>{material.required ? <Tag color="red">必交</Tag> : <Tag>选交</Tag>}</Space>}
                description={
                  <Space direction="vertical" size={4}>
                    <Text>{material.description || material.missing_message || '-'}</Text>
                    <Text type="secondary">
                      {materialCount(material)}
                      {material.accepted_types?.length ? ` · 支持格式：${material.accepted_types.join('、')}` : ''}
                      {material.requires_template ? ' · 需使用模板' : ''}
                    </Text>
                  </Space>
                }
              />
            </List.Item>
          )}
        />
      </Card>

      <Card title="填写字段" className="content-card">
        <List
          dataSource={fields}
          locale={{ emptyText: '暂无填写字段' }}
          renderItem={(field) => (
            <List.Item>
              <List.Item.Meta
                title={<Space wrap><span>{field.label}</span>{field.required ? <Tag color="red">必填</Tag> : <Tag>选填</Tag>}</Space>}
                description={
                  <Space direction="vertical" size={4}>
                    <Text>{field.description || '-'}</Text>
                    {field.source_material && <Text type="secondary">参考材料：{field.source_material}</Text>}
                  </Space>
                }
              />
            </List.Item>
          )}
        />
      </Card>

      <Card title="审核规则" className="content-card">
        <List
          dataSource={rules}
          locale={{ emptyText: '暂无审核规则' }}
          renderItem={(rule) => (
            <List.Item>
              <List.Item.Meta
                title={rule.name}
                description={
                  <Space direction="vertical" size={4}>
                    <Text>{rule.applicant_message || rule.message || '-'}</Text>
                    <Text type="secondary">来源：{sourceLabel(rule.source)}</Text>
                  </Space>
                }
              />
            </List.Item>
          )}
        />
      </Card>

      <Card title="模板下载" className="content-card">
        <List
          dataSource={templates}
          locale={{ emptyText: '暂无模板' }}
          renderItem={(template) => (
            <List.Item
              actions={template.download_url ? [
                <Button
                  key="download"
                  icon={<DownloadOutlined />}
                  onClick={() => downloadFile(template.download_url, template.name).catch(() => message.error('模板下载失败'))}
                >
                  下载
                </Button>,
              ] : []}
            >
              <List.Item.Meta
                title={template.name}
                description={`${template.description || '任务模板'} · ${template.file_type || '文件'} · ${template.version || '未标注版本'}`}
              />
            </List.Item>
          )}
        />
      </Card>

      {parameters.length > 0 && (
        <Card title="公开参数" className="content-card">
          <Descriptions bordered column={1} size="small">
            {parameters.map(([key, value]) => (
              <Descriptions.Item label={parameterLabel(key)} key={key}>{displayValue(value)}</Descriptions.Item>
            ))}
          </Descriptions>
        </Card>
      )}
    </Space>
  )
}

function reviewProblems(review?: ReviewResult | null, studentView = false) {
  if (!review) return []
  const findings = (review.findings || []).map((item) => ({
    text: item.description || item.suggestion || item.finding_type,
    meta: item.file_name || item.field_key,
  }))
  const basics = [
    ...(review.missing_fields || []).map((item) => ({ text: `${item} 未填写`, meta: '字段' })),
    ...(review.missing_materials || []).map((item) => ({ text: `${item} 未上传`, meta: '材料' })),
    ...(review.template_errors || []).map((item) => ({ text: item, meta: '模板' })),
    ...(review.risk_items || []).map((item) => ({ text: item, meta: '风险' })),
    ...(review.suggestions || []).map((item) => ({ text: item, meta: '建议' })),
  ]
  return studentView ? [...findings, ...basics].filter((item) => item.text) : [...findings, ...basics]
}

function ReviewPanel({ review, studentView }: { review?: ReviewResult | null; studentView?: boolean }) {
  if (!review) return <Text type="secondary">AI 审批：暂无当轮结果</Text>
  const problems = reviewProblems(review, studentView)
  return (
    <Space direction="vertical" className="page-stack">
      <Text>
        AI 审批：{statusLabel(review.status)}
        {!studentView && <> / 风险：{review.risk_level} / 置信度：{review.confidence} / 路由：{review.route}</>}
      </Text>
      <List
        size="small"
        dataSource={problems}
        locale={{ emptyText: '暂无问题' }}
        renderItem={(item) => <List.Item>{item.text}<Text type="secondary"> {item.meta}</Text></List.Item>}
      />
    </Space>
  )
}

function reviewNeedsAttention(review?: ReviewResult | null) {
  if (!review) return false
  const positiveStatuses = ['ready_for_review', 'auto_approved', 'approved']
  return !positiveStatuses.includes(review.status) || reviewProblems(review).length > 0 || review.risk_level === 'high'
}

function AdminReviewPanel({ review }: { review?: AdminReviewResult | null }) {
  if (!review) return <Text>人工审批：未进入人工审批</Text>
  return (
    <Descriptions column={1} size="small">
      <Descriptions.Item label="人工审批">{statusLabel(review.decision)}</Descriptions.Item>
      <Descriptions.Item label="审批意见">{review.comment || '-'}</Descriptions.Item>
      <Descriptions.Item label="审批时间">{review.reviewed_at || '-'}</Descriptions.Item>
    </Descriptions>
  )
}

function VersionSnapshot({ archive, task, studentView }: { archive: SubmissionVersionArchive; task: ApprovalTask; studentView?: boolean }) {
  const { version, review, admin_review } = archive
  const fieldLabelByKey = new Map((task.fields || []).map((field) => [field.field_key, field.label]))
  return (
    <Space direction="vertical" size={16} className="page-stack">
      <Card title={`第 ${version.version_no} 轮提交内容`} className="content-card">
        <Descriptions bordered column={1} size="small">
          <Descriptions.Item label="提交时间">{version.created_at}</Descriptions.Item>
          <Descriptions.Item label="当轮结束状态">{statusTag(version.status)}</Descriptions.Item>
          {Object.entries(version.form_payload || {}).map(([key, value]) => (
            <Descriptions.Item label={fieldLabelByKey.get(key) || key} key={key}>{displayValue(value)}</Descriptions.Item>
          ))}
        </Descriptions>
      </Card>
      <Card title="当轮上传材料" className="content-card">
        <List
          dataSource={version.files || []}
          locale={{ emptyText: '当轮未上传材料' }}
          renderItem={(file, index) => {
            const name = String(file.name || file.material_name || `材料-${index + 1}`)
            return (
              <List.Item
                actions={[
                  <Button
                    key="download"
                    icon={<DownloadOutlined />}
                    onClick={() => downloadFile(fileDownloadUrl(file), name).catch(() => message.error('文件下载失败'))}
                  >
                    下载
                  </Button>,
                ]}
              >
                <List.Item.Meta
                  title={name}
                  description={`${String(file.material_name || '未标注材料')} · ${String(file.type || 'file')}`}
                />
              </List.Item>
            )
          }}
        />
      </Card>
      <Card title="当轮 AI 审批结果" className="content-card"><ReviewPanel review={review} studentView={studentView} /></Card>
      <Card title="当轮人工审批结果" className="content-card"><AdminReviewPanel review={admin_review} /></Card>
    </Space>
  )
}

export function ApplicationDossierView({
  dossier,
  mode,
  onReviewed,
}: {
  dossier: SubmissionDossier
  mode: 'admin' | 'student'
  onReviewed?: () => Promise<void> | void
}) {
  const [loadingAction, setLoadingAction] = useState<string | null>(null)
  const canReview = mode === 'admin' && manualReviewActionStatuses.includes(dossier.submission.status)
  const latestVersion = dossier.versions[dossier.versions.length - 1]
  const activeKey = useMemo(() => String(latestVersion?.version.version_no || dossier.versions[0]?.version.version_no || 1), [dossier.versions, latestVersion])

  const decide = (decision: 'approved' | 'need_revision') => {
    let comment = decision === 'approved' ? '复核通过。' : ''
    const needsAttention = decision === 'approved' && reviewNeedsAttention(dossier.latest_review)
    Modal.confirm({
      title: decision === 'approved' ? '通过申请' : '驳回并要求补正',
      content: (
        <Space direction="vertical" className="page-stack">
          {needsAttention && (
            <Alert
              showIcon
              type="warning"
              message="AI 初审仍存在问题或风险，请确认已人工核验材料并愿意以人工结论作为最终结果。"
            />
          )}
          <textarea
            className="ant-input"
            rows={4}
            placeholder={decision === 'approved' ? '填写审批意见' : '填写驳回意见和补正要求，用户将按此修改后重新提交'}
            onChange={(event) => { comment = event.target.value }}
          />
        </Space>
      ),
      okText: needsAttention ? '确认人工通过' : '确认',
      cancelText: '取消',
      onOk: async () => {
        if (decision === 'need_revision' && !comment.trim()) {
          message.warning('请填写驳回意见和补正要求')
          return Promise.reject()
        }
        setLoadingAction(decision)
        try {
          await adminReview(dossier.submission.id, { decision, comment })
          await onReviewed?.()
          message.success(decision === 'approved' ? '审批通过，申请已完成' : '已驳回，用户可按要求补正')
        } finally {
          setLoadingAction(null)
        }
      },
    })
  }

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <Card className="content-card">
        <Descriptions bordered column={2} size="small">
          <Descriptions.Item label="任务">{dossier.task.title}</Descriptions.Item>
          <Descriptions.Item label="申请人">{dossier.student?.name || dossier.submission.student_id || '-'}</Descriptions.Item>
          <Descriptions.Item label="当前状态">{statusTag(dossier.submission.status)}</Descriptions.Item>
          <Descriptions.Item label="当前轮次">第 {dossier.submission.current_round} 轮</Descriptions.Item>
          <Descriptions.Item label="最新提交时间">{latestVersion?.version.created_at || '-'}</Descriptions.Item>
          <Descriptions.Item label="是否需要人工处理">{dossier.needs_manual_review ? <Tag color="purple">是</Tag> : <Tag>否</Tag>}</Descriptions.Item>
        </Descriptions>
      </Card>
      {mode === 'student' && (
        <Alert
          showIcon
          type={dossier.submission.status === 'need_revision' ? 'warning' : dossier.submission.status === 'ready_for_review' ? 'info' : 'success'}
          message={dossier.submission.status === 'need_revision' ? '请根据问题修改上一轮内容后提交补正。' : dossier.submission.status === 'ready_for_review' ? 'AI 初审已完成，正在等待人工审批。' : statusLabel(dossier.submission.status)}
        />
      )}
      {canReview && (
        <Card className="content-card">
          <Space>
            <Button loading={loadingAction === 'approved'} onClick={() => decide('approved')}>通过</Button>
            <Button danger loading={loadingAction === 'need_revision'} onClick={() => decide('need_revision')}>驳回</Button>
          </Space>
        </Card>
      )}
      {mode === 'admin' && !canReview && <Alert showIcon type="info" message="当前申请不处于待人工审批状态，只能查看。" />}
      <TaskRequirementsSection task={dossier.task} />
      <div>
        <Card title="历史提交轮次" className="content-card">
          <Tabs
            defaultActiveKey={activeKey}
            items={dossier.versions.map((archive) => ({
              key: String(archive.version.version_no),
              label: `第 ${archive.version.version_no} 轮`,
              children: <VersionSnapshot archive={archive} task={dossier.task} studentView={mode === 'student'} />,
            }))}
          />
        </Card>
      </div>
    </Space>
  )
}
