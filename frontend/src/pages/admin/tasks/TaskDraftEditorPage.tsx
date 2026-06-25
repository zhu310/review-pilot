import { Button, Card, Descriptions, Form, Input, InputNumber, Modal, Select, Space, Switch, Table, Tabs, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  confirmRule,
  createField,
  createMaterial,
  deleteField,
  deleteMaterial,
  getTask,
  ignoreRule,
  listSceneTemplates,
  publishTask,
  updateField,
  updateMaterial,
  updateRule,
  updateTask,
} from '../../../api/tasks'
import { PageTitle } from '../../../components/common/PageTitle'
import { TaskParameterForm, normalizeParameterValues, parameterInitialValues } from '../../../components/tasks/TaskParameterForm'
import { useUnsavedChangesGuard } from '../../../hooks/useUnsavedChangesGuard'
import type { ApprovalTask, MaterialRequirement, SceneTemplateVersion, TaskField, TaskParameterSchema, TaskRule } from '../../../types'

const { Text } = Typography

const emptyMaterial: Omit<MaterialRequirement, 'id'> = {
  name: '',
  description: '',
  required: true,
  accepted_types: [],
  min_count: 1,
  max_count: 1,
  requires_template: false,
  missing_message: '',
}

const emptyField: TaskField = {
  field_key: '',
  label: '',
  description: '',
  data_type: 'text',
  required: true,
  source_material: '',
  allow_ai_suggestion: true,
}

function splitTypes(value?: string[] | string) {
  if (Array.isArray(value)) return value
  return String(value || '').split(/[,，\s]+/).map((item) => item.trim()).filter(Boolean)
}

function ruleState(rule: TaskRule) {
  if (rule.decision === 'ignored') return <Tag>已忽略</Tag>
  if (!rule.enabled) return <Tag>停用</Tag>
  if (rule.confirmed === false) return <Tag color="orange">待确认</Tag>
  return <Tag color="green">已确认</Tag>
}

function sourceLabel(source?: string) {
  if (source === 'system_default') return '系统基础检查'
  if (source === 'scene_default') return '场景默认规则'
  if (source === 'suggested') return '系统建议'
  return '管理员自定义'
}

function creationLabel(source?: string) {
  if (source === 'scene') return '场景创建'
  if (source === 'history') return '历史复制'
  if (source === 'custom') return '自定义创建'
  return '任务配置'
}

function taskStatusLabel(status?: string) {
  if (status === 'draft') return '草稿'
  if (status === 'published') return '已发布'
  return status || '-'
}

function makeFieldKey(label?: string) {
  const ascii = String(label || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
  return ascii || `field_${Date.now()}`
}

export function TaskDraftEditorPage() {
  const { taskId = '' } = useParams()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const [task, setTask] = useState<ApprovalTask | null>(null)
  const [sceneVersions, setSceneVersions] = useState<SceneTemplateVersion[]>([])
  const [activeKey, setActiveKey] = useState(searchParams.get('step') || 'basic')
  const [dirty, setDirty] = useState(false)
  const [form] = Form.useForm()
  const [materialForm] = Form.useForm()
  const [fieldForm] = Form.useForm()
  const [editingMaterial, setEditingMaterial] = useState<MaterialRequirement | null | 'new'>(null)
  const [editingField, setEditingField] = useState<TaskField | null | 'new'>(null)

  useUnsavedChangesGuard(dirty)

  const load = async () => {
    const [{ data: taskData }, scenes] = await Promise.all([
      getTask(Number(taskId)),
      listSceneTemplates().catch(() => ({ data: [] })),
    ])
    setTask(taskData)
    setSceneVersions(scenes.data.flatMap((scene) => scene.versions))
  }

  useEffect(() => { load() }, [taskId])

  const parameterSchema: TaskParameterSchema[] = useMemo(() => (
    sceneVersions.find((version) => version.id === task?.scene_template_version_id)?.parameter_schema || []
  ), [sceneVersions, task])

  useEffect(() => {
    if (task) {
      form.setFieldsValue({
        title: task.title,
        description: task.description,
        start_at: task.start_at,
        end_at: task.end_at,
        ...parameterInitialValues(parameterSchema, task.parameter_values || {}),
      })
      setDirty(false)
    }
  }, [task, parameterSchema, form])

  const readonly = task?.status !== 'draft'

  const refreshFromResponse = (next: ApprovalTask) => {
    setTask(next)
    setDirty(false)
  }

  const save = async () => {
    const values = await form.validateFields()
    const parameter_values = normalizeParameterValues(parameterSchema, values)
    const { data } = await updateTask(Number(taskId), {
      title: values.title,
      description: values.description,
      start_at: values.start_at,
      end_at: values.end_at,
      parameter_values,
    })
    refreshFromResponse(data)
    message.success('已保存')
  }

  const publish = async () => {
    const values = await form.validateFields()
    const parameter_values = normalizeParameterValues(parameterSchema, values)
    await updateTask(Number(taskId), {
      title: values.title,
      description: values.description,
      start_at: values.start_at,
      end_at: values.end_at,
      parameter_values,
    })
    setDirty(false)
    await publishTask(Number(taskId))
    message.success('任务已发布')
    navigate('/admin/tasks')
  }

  const openMaterial = (material?: MaterialRequirement) => {
    setEditingMaterial(material || 'new')
    materialForm.setFieldsValue(material ? { ...material, accepted_types: material.accepted_types.join(', ') } : emptyMaterial)
  }

  const submitMaterial = async () => {
    const values = await materialForm.validateFields()
    const payload = { ...emptyMaterial, ...values, accepted_types: splitTypes(values.accepted_types) }
    const response = editingMaterial === 'new'
      ? await createMaterial(Number(taskId), payload)
      : await updateMaterial(Number(taskId), (editingMaterial as MaterialRequirement).id, payload)
    refreshFromResponse(response.data)
    setEditingMaterial(null)
    message.success('材料要求已保存')
  }

  const openField = (field?: TaskField) => {
    setEditingField(field || 'new')
    fieldForm.setFieldsValue(field || { ...emptyField, field_key: '' })
  }

  const submitField = async () => {
    const values = await fieldForm.validateFields()
    const payload = { ...emptyField, ...values, field_key: values.field_key || makeFieldKey(values.label) }
    const response = editingField === 'new'
      ? await createField(Number(taskId), payload)
      : await updateField(Number(taskId), (editingField as TaskField).field_key, payload)
    refreshFromResponse(response.data)
    setEditingField(null)
    message.success('字段要求已保存')
  }

  const materialColumns: ColumnsType<MaterialRequirement> = [
    { title: '材料名称', dataIndex: 'name' },
    { title: '必交', dataIndex: 'required', render: (value) => value ? <Tag color="red">必交</Tag> : <Tag>选交</Tag> },
    { title: '允许类型', dataIndex: 'accepted_types', render: (value: string[]) => value.join('、') || '-' },
    { title: '数量', render: (_, row) => `${row.min_count}-${row.max_count}` },
    { title: '模板', dataIndex: 'requires_template', render: (value) => value ? '要求' : '-' },
    { title: '申请人说明', dataIndex: 'description', ellipsis: true },
    {
      title: '操作',
      render: (_, row) => (
        <Space>
          <Button size="small" disabled={readonly} onClick={() => openMaterial(row)}>编辑</Button>
          <Button
            size="small"
            danger
            disabled={readonly}
            onClick={() => Modal.confirm({
              title: '删除材料要求',
              content: '删除前请确认没有字段或规则引用该材料。',
              onOk: async () => {
                const { data } = await deleteMaterial(Number(taskId), row.id)
                refreshFromResponse(data)
              },
            })}
          >删除</Button>
        </Space>
      ),
    },
  ]

  const fieldColumns: ColumnsType<TaskField> = [
    { title: '字段名称', dataIndex: 'label' },
    { title: '必填', dataIndex: 'required', render: (value) => value ? <Tag color="red">必填</Tag> : <Tag>选填</Tag> },
    { title: '数据类型', dataIndex: 'data_type' },
    { title: '来源材料', dataIndex: 'source_material', render: (value) => value || <Text type="secondary">未指定</Text> },
    { title: '申请人说明', dataIndex: 'description', ellipsis: true },
    {
      title: '操作',
      render: (_, row) => (
        <Space>
          <Button size="small" disabled={readonly} onClick={() => openField(row)}>编辑</Button>
          <Button
            size="small"
            danger
            disabled={readonly}
            onClick={() => Modal.confirm({
              title: '删除字段要求',
              content: '如字段被规则引用，后端会拒绝删除并返回受影响规则。',
              onOk: async () => {
                const { data } = await deleteField(Number(taskId), row.field_key)
                refreshFromResponse(data)
              },
            })}
          >删除</Button>
        </Space>
      ),
    },
  ]

  const ruleColumns: ColumnsType<TaskRule> = [
    { title: '规则', dataIndex: 'name', render: (_, row) => <Space direction="vertical" size={0}><Text strong>{row.name}</Text><Text type="secondary">{row.message || row.applicant_message || '-'}</Text></Space> },
    { title: '来源', dataIndex: 'source', render: (value) => <Tag>{sourceLabel(value)}</Tag> },
    { title: '状态', render: (_, row) => <Space>{row.enabled ? <Tag color="blue">启用</Tag> : <Tag>停用</Tag>}{ruleState(row)}</Space> },
    {
      title: '操作',
      render: (_, row) => (
        <Space>
          {row.source !== 'system_default' && row.confirmed === false && row.decision !== 'ignored' && (
            <Button size="small" disabled={readonly || !row.id} onClick={async () => refreshFromResponse((await confirmRule(Number(taskId), Number(row.id))).data)}>确认</Button>
          )}
          {row.source !== 'system_default' && row.decision !== 'ignored' && (
            <Button size="small" disabled={readonly || !row.id} onClick={async () => refreshFromResponse((await ignoreRule(Number(taskId), Number(row.id))).data)}>忽略</Button>
          )}
          <Switch
            size="small"
            checked={row.enabled}
            disabled={readonly || !row.id || row.decision === 'ignored'}
            onChange={async (enabled) => refreshFromResponse((await updateRule(Number(taskId), Number(row.id), { enabled })).data)}
          />
        </Space>
      ),
    },
  ]

  if (!task) return null

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle
        title={task.title}
        description="三种创建来源统一在这里维护草稿信息、材料字段和审核要求。"
        extra={<><Button disabled={readonly} onClick={save}>保存</Button><Button type="primary" disabled={readonly} onClick={publish}>发布</Button></>}
      />
      <Card className="content-card">
        <Descriptions column={4} size="small">
          <Descriptions.Item label="创建来源"><Tag>{creationLabel(task.creation_source)}</Tag></Descriptions.Item>
          <Descriptions.Item label="场景版本">{task.scene_template_version_id ? `版本 ${task.scene_template_version_id}` : '-'}</Descriptions.Item>
          <Descriptions.Item label="状态"><Tag>{taskStatusLabel(task.status)}</Tag></Descriptions.Item>
          <Descriptions.Item label="版本">{task.current_task_version_id || '-'}</Descriptions.Item>
        </Descriptions>
      </Card>
      <Form form={form} layout="vertical" onValuesChange={() => setDirty(true)}>
        <Tabs activeKey={activeKey} onChange={setActiveKey} items={[
          {
            key: 'basic',
            label: '基本信息与参数',
            children: (
              <Card className="content-card">
                <Form.Item label="任务名称" name="title" rules={[{ required: true }]}><Input disabled={readonly} /></Form.Item>
                <Form.Item label="任务说明 / 自然语言要求" name="description"><Input.TextArea rows={5} disabled={readonly} placeholder="可以先粘贴完整通知、申请条件、材料要求和审批口径，再逐步拆成材料、字段和审核要求。" /></Form.Item>
                <Form.Item label="申请开始时间" name="start_at"><Input disabled={readonly} placeholder="YYYY-MM-DD" /></Form.Item>
                <Form.Item label="申请截止时间" name="end_at"><Input disabled={readonly} placeholder="YYYY-MM-DD" /></Form.Item>
                <TaskParameterForm schema={parameterSchema} values={task.parameter_values || {}} />
              </Card>
            ),
          },
          {
            key: 'materials',
            label: '材料与字段',
            children: (
              <Space direction="vertical" size={16} className="page-stack">
                <Card title="材料要求" extra={<Button disabled={readonly} onClick={() => openMaterial()}>新增材料</Button>} className="content-card">
                  <Table rowKey="id" columns={materialColumns} dataSource={task.materials} pagination={false} />
                </Card>
                <Card title="字段要求" extra={<Button disabled={readonly || task.materials.length === 0} onClick={() => openField()}>新增字段</Button>} className="content-card">
                  <Table rowKey="field_key" columns={fieldColumns} dataSource={task.fields} pagination={false} />
                </Card>
              </Space>
            ),
          },
          {
            key: 'rules',
            label: '审核要求',
            children: (
              <Card className="content-card">
                <Table rowKey={(row) => String(row.id || row.name)} columns={ruleColumns} dataSource={task.rules} pagination={false} />
              </Card>
            ),
          },
        ]} />
      </Form>

      <Modal title={editingMaterial === 'new' ? '新增材料要求' : '编辑材料要求'} open={Boolean(editingMaterial)} onCancel={() => setEditingMaterial(null)} onOk={submitMaterial}>
        <Form form={materialForm} layout="vertical">
          <Form.Item label="材料名称" name="name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item label="是否必交" name="required" valuePropName="checked"><Switch /></Form.Item>
          <Form.Item label="允许文件类型" name="accepted_types"><Input placeholder="pdf, docx, jpg" /></Form.Item>
          <Space>
            <Form.Item label="最少数量" name="min_count" rules={[{ required: true }]}><InputNumber min={0} /></Form.Item>
            <Form.Item label="最多数量" name="max_count" rules={[{ required: true }]}><InputNumber min={0} /></Form.Item>
          </Space>
          <Form.Item label="是否要求模板" name="requires_template" valuePropName="checked"><Switch /></Form.Item>
          <Form.Item label="申请人可见说明" name="description"><Input.TextArea rows={3} /></Form.Item>
          <Form.Item label="缺失提示" name="missing_message"><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>

      <Modal title={editingField === 'new' ? '新增字段要求' : '编辑字段要求'} open={Boolean(editingField)} onCancel={() => setEditingField(null)} onOk={submitField}>
        <Form form={fieldForm} layout="vertical">
          <Form.Item name="field_key" hidden><Input /></Form.Item>
          <Form.Item label="字段名称" name="label" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item label="是否必填" name="required" valuePropName="checked"><Switch /></Form.Item>
          <Form.Item label="数据类型" name="data_type"><Select options={['text', 'date', 'integer', 'decimal', 'enum', 'boolean'].map((value) => ({ value, label: value }))} /></Form.Item>
          <Form.Item label="来源材料" name="source_material" rules={[{ required: true }]}>
            <Select options={task.materials.map((item) => ({ value: item.name, label: item.name }))} />
          </Form.Item>
          <Form.Item label="申请人可见说明" name="description"><Input.TextArea rows={3} /></Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}
