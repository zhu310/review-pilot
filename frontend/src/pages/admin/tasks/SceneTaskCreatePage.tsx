import { Button, Card, Col, List, Radio, Row, Space, Typography, message } from 'antd'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { PageTitle } from '../../../components/common/PageTitle'
import { createTaskFromScene, listSceneTemplates } from '../../../api/tasks'
import type { SceneTemplate, SceneTemplateVersion } from '../../../types'

const { Paragraph, Text, Title } = Typography

export function SceneTaskCreatePage() {
  const navigate = useNavigate()
  const [scenes, setScenes] = useState<SceneTemplate[]>([])
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    listSceneTemplates().then(({ data }) => {
      setScenes(data)
      setSelectedVersionId(data[0]?.versions[0]?.id || null)
    })
  }, [])

  const selectedVersion: SceneTemplateVersion | undefined = scenes.flatMap((scene) => scene.versions).find((version) => version.id === selectedVersionId)

  const submit = async () => {
    if (!selectedVersionId) return
    setLoading(true)
    try {
      const { data } = await createTaskFromScene({ scene_template_version_id: selectedVersionId })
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
      <PageTitle title="从场景创建" description="选择场景版本不会自动保存；点击创建任务后才会进入草稿箱。" />
      <Row gutter={[16, 16]}>
        <Col xs={24} xl={10}>
          <Card title="可用场景" className="content-card">
            <Radio.Group value={selectedVersionId} onChange={(event) => setSelectedVersionId(event.target.value)} className="page-stack">
              <Space direction="vertical" className="page-stack">
                {scenes.map((scene) => scene.versions.map((version) => (
                  <Radio key={version.id} value={version.id}>
                    <Space direction="vertical" size={2}>
                      <Text strong>{scene.name}</Text>
                      <Text type="secondary">{version.display_name}</Text>
                    </Space>
                  </Radio>
                )))}
              </Space>
            </Radio.Group>
          </Card>
        </Col>
        <Col xs={24} xl={14}>
          <Card className="content-card" title="场景摘要">
            {selectedVersion ? (
              <Space direction="vertical" size={14} className="page-stack">
                <Title level={4}>{selectedVersion.display_name}</Title>
                <Paragraph type="secondary">{scenes.find((scene) => scene.id === selectedVersion.scene_template_id)?.description}</Paragraph>
                <List header={<Text strong>材料摘要</Text>} dataSource={selectedVersion.specification_summary?.materials || []} renderItem={(item) => <List.Item>{String(item.name)}{item.required ? '（必交）' : ''}</List.Item>} />
                <List header={<Text strong>字段摘要</Text>} dataSource={selectedVersion.specification_summary?.fields || []} renderItem={(item) => <List.Item>{String(item.label)} - {String(item.source_material || '任务材料')}</List.Item>} />
                <List header={<Text strong>规则摘要</Text>} dataSource={selectedVersion.specification_summary?.rules || []} renderItem={(item) => <List.Item>{item}</List.Item>} />
                <Button type="primary" loading={loading} onClick={submit}>创建任务</Button>
              </Space>
            ) : <Text type="secondary">请选择场景版本。</Text>}
          </Card>
        </Col>
      </Row>
    </Space>
  )
}
