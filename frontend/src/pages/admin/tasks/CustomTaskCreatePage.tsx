import { Button, Card, Form, Input, Select, Space, message } from 'antd'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createCustomTask } from '../../../api/tasks'
import { PageTitle } from '../../../components/common/PageTitle'
import { useUnsavedChangesGuard } from '../../../hooks/useUnsavedChangesGuard'

export function CustomTaskCreatePage() {
  const navigate = useNavigate()
  const [form] = Form.useForm()
  const [dirty, setDirty] = useState(false)
  const [loading, setLoading] = useState(false)
  useUnsavedChangesGuard(dirty)

  const submit = async (values: { title: string; category: string; description?: string }) => {
    setLoading(true)
    try {
      const { data } = await createCustomTask(values)
      setDirty(false)
      message.success('任务已创建，请继续配置')
      navigate(`/admin/tasks/${data.id}/edit`)
    } catch {
      message.error('创建失败，请重新登录或稍后重试')
    } finally {
      setLoading(false)
    }
  }

  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="新建自定义任务" description="填写基础信息不会自动保存；点击创建任务后才会进入草稿箱。" />
      <Card className="content-card">
        <Form form={form} layout="vertical" onFinish={submit} onValuesChange={() => setDirty(true)} initialValues={{ category: 'general' }}>
          <Form.Item label="任务名称" name="title" rules={[{ required: true, message: '请填写任务名称' }]}><Input /></Form.Item>
          <Form.Item label="任务类别" name="category" rules={[{ required: true }]}><Select options={[{ value: 'general', label: '通用审批' }, { value: 'score_recognition', label: '加分认定' }, { value: 'practice', label: '实践实习' }, { value: 'research', label: '科研成果' }]} /></Form.Item>
          <Form.Item label="任务说明 / 自然语言要求" name="description"><Input.TextArea rows={5} placeholder="可以先粘贴完整通知、申请条件、材料要求和审批口径。" /></Form.Item>
          <Space>
            <Button type="primary" htmlType="submit" loading={loading}>创建任务</Button>
          </Space>
        </Form>
      </Card>
      {dirty && <div className="leave-warning">当前有未保存内容，离开前请确认。</div>}
    </Space>
  )
}
