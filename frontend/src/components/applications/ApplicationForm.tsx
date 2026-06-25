import { Button, Card, Form, Input, Select, Upload, message } from 'antd'
import { CloudUploadOutlined } from '@ant-design/icons'
import type { UploadFile } from 'antd/es/upload/interface'
import { useEffect, useState } from 'react'
import { resubmitApplication, submitApplication, uploadAsset } from '../../api/applications'
import type { ApprovalTask, Submission, SubmissionVersion, UserProfile } from '../../types'

function numericAssetId(value: unknown, downloadUrl?: unknown) {
  if (typeof value === 'number' && Number.isInteger(value)) return value
  if (typeof value === 'string' && /^\d+$/.test(value)) return Number(value)
  const match = typeof downloadUrl === 'string' ? downloadUrl.match(/\/assets\/(\d+)\/download/) : null
  return match ? Number(match[1]) : null
}

function errorMessage(error: unknown, fallback: string) {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      if (typeof item === 'string') return item
      const record = item as { msg?: string; loc?: unknown[] }
      return `${record.loc?.join('.') || '请求参数'}：${record.msg || '格式不正确'}`
    }).join('；')
  }
  if (typeof detail === 'string') return detail
  return fallback
}

function inferMaterial(task: ApprovalTask | null, fileName: string) {
  const lower = fileName.toLowerCase()
  const explicit = task?.materials.find((item) => fileName.includes(item.name))
  if (explicit) return explicit
  const extension = lower.split('.').pop() || ''
  return task?.materials.find((item) => item.accepted_types.includes(extension)) || task?.materials[0]
}

function previousFilesToUploadList(files: Record<string, unknown>[] = []) {
  return files.map((file, index) => ({
    uid: `previous-${String(file.asset_id || index)}`,
    name: String(file.name || file.material_name || `已上传材料-${index + 1}`),
    status: 'done' as const,
    response: file,
  }))
}

function mergeUploadFiles(current: UploadFile[], next: UploadFile[]) {
  const merged = new Map<string, UploadFile>()
  current.forEach((file) => merged.set(file.uid, file))
  next.forEach((file) => merged.set(file.uid, file))
  return Array.from(merged.values())
}

export function ApplicationForm({
  user,
  tasks,
  task,
  submission,
  latestVersion,
  onDone,
  onDirtyChange,
  disabled = false,
}: {
  user: UserProfile
  tasks: ApprovalTask[]
  task: ApprovalTask | null
  submission?: Submission | null
  latestVersion?: SubmissionVersion | null
  onDone: (submission: Submission) => void | Promise<void>
  onDirtyChange?: (dirty: boolean) => void
  disabled?: boolean
}) {
  const [form] = Form.useForm()
  const [fileList, setFileList] = useState<UploadFile[]>([])
  const [loading, setLoading] = useState(false)
  const currentTask = task || tasks.find((item) => item.id === submission?.task_id) || tasks[0] || null
  const isRevision = Boolean(submission)

  useEffect(() => {
    const basePayload = latestVersion?.form_payload || submission?.form_payload || {}
    form.setFieldsValue({
      task_id: submission?.task_id || currentTask?.id,
      student_name: String(basePayload.student_name || user.name || ''),
      student_id: String(basePayload.student_id || ''),
      project_level: String(basePayload.project_level || ''),
      template_version: String((latestVersion?.files?.[0]?.template_version as string) || '2026-v1'),
      ...basePayload,
    })
    setFileList(previousFilesToUploadList(latestVersion?.files || submission?.files || []))
    onDirtyChange?.(false)
  }, [submission?.id, latestVersion?.id, currentTask?.id])

  const submit = async (values: Record<string, unknown>) => {
    const selectedTask = tasks.find((item) => item.id === values.task_id) || currentTask
    if (!selectedTask) {
      message.error('请选择任务')
      return
    }
    setLoading(true)
    try {
      const existingFiles = fileList
        .filter((file) => !file.originFileObj && (file as UploadFile & { response?: Record<string, unknown> }).response)
        .flatMap((file) => {
          const existing = (file as UploadFile & { response?: Record<string, unknown> }).response || {}
          const assetId = numericAssetId(existing.asset_id, existing.download_url)
          if (!assetId) return []
          const material = inferMaterial(selectedTask, file.name)
          return [{
            asset_id: assetId,
            name: existing.name || file.name,
            type: existing.type || file.name.split('.').pop() || 'file',
            template_version: values.template_version,
            material_id: existing.material_id || material?.id,
            material_name: existing.material_name || material?.name || '',
            download_url: existing.download_url,
          }]
        })
      const uploaded = []
      for (const file of fileList.filter((item) => item.originFileObj)) {
        const asset = (await uploadAsset(file.originFileObj as File, 'submission_material', '申请人上传的申请材料')).data
        const material = inferMaterial(selectedTask, asset.original_name)
        uploaded.push({
          asset_id: asset.id,
          name: asset.original_name,
          type: asset.file_type || asset.original_name.split('.').pop() || 'file',
          template_version: values.template_version,
          material_id: material?.id,
          material_name: material?.name || '',
          download_url: asset.download_url,
        })
      }
      const formPayload = { ...values }
      delete formPayload.task_id
      delete formPayload.template_version
      const payload = {
        title: isRevision ? `${values.student_name || '申请人'}的补正材料包` : `${values.student_name || '申请人'}的申请材料包`,
        form_payload: formPayload,
        files: [...existingFiles, ...uploaded],
      }
      const { data } = isRevision && submission
        ? await resubmitApplication(submission.id, payload)
        : await submitApplication(Number(values.task_id), payload)
      if (!isRevision) {
        message.success('材料包已提交，系统已生成初审结果')
      }
      onDirtyChange?.(false)
      await onDone(data)
    } catch (error) {
      message.error(errorMessage(error, isRevision ? '补正提交失败，请重新登录或稍后重试' : '申请提交失败，请重新登录或稍后重试'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <Card title={isRevision ? '补正后重新提交' : '上传材料包'} className="content-card">
      <Form form={form} layout="vertical" disabled={disabled} onFinish={submit} onValuesChange={() => onDirtyChange?.(true)}>
        <Form.Item label="选择任务" name="task_id" rules={[{ required: true }]}><Select disabled={isRevision || disabled} options={tasks.map((item) => ({ value: item.id, label: item.title }))} /></Form.Item>
        <Form.Item label="姓名" name="student_name" rules={[{ required: true }]}><Input /></Form.Item>
        <Form.Item label="学号" name="student_id" rules={[{ required: true }]}><Input /></Form.Item>
        <Form.Item label="项目级别" name="project_level"><Input /></Form.Item>
        <Form.Item label="表格模板版本" name="template_version"><Select options={[{ value: '2024-v1', label: '旧版 2024-v1' }, { value: '2026-v1', label: '正式版 2026-v1' }]} /></Form.Item>
        <Upload.Dragger
          disabled={disabled}
          beforeUpload={() => false}
          multiple
          fileList={fileList}
          onRemove={(file) => {
            setFileList((current) => current.filter((item) => item.uid !== file.uid))
            onDirtyChange?.(true)
          }}
          onChange={({ file, fileList: next }) => {
            setFileList((current) => (
              file.status === 'removed'
                ? current.filter((item) => item.uid !== file.uid)
                : mergeUploadFiles(current, next)
            ))
            onDirtyChange?.(true)
          }}
        >
          <p className="ant-upload-drag-icon"><CloudUploadOutlined /></p>
          <p className="ant-upload-text">可一次或分多次上传多个材料；未替换的历史附件会沿用上一版本 asset</p>
        </Upload.Dragger>
        <Button type="primary" htmlType="submit" className="submit-button" loading={loading} disabled={disabled}>{isRevision ? '提交补正' : '提交申请'}</Button>
      </Form>
    </Card>
  )
}
