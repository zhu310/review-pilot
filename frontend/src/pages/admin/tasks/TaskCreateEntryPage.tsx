import { Card, Col, Row, Space, Typography } from 'antd'
import { Link } from 'react-router-dom'
import { PageTitle } from '../../../components/common/PageTitle'

const { Paragraph, Title } = Typography

const entries = [
  { to: '/admin/tasks/new/scene', title: '从场景创建', desc: '选择系统内置或学校推荐场景，确认本次日期、范围和材料要求。' },
  { to: '/admin/tasks/new/history', title: '复制历史任务', desc: '复用过去已经发布的任务，但需要重新确认日期、学年和截止时间等时效性参数。' },
  { to: '/admin/tasks/new/custom', title: '新建自定义任务', desc: '没有合适场景时，从系统通用规则开始创建。' },
]

export function TaskCreateEntryPage() {
  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="新建任务" description="选择创建方式不会自动保存；点击创建任务后才会进入草稿箱。" />
      <Row gutter={[16, 16]}>
        {entries.map((item) => (
          <Col xs={24} md={8} key={item.to}>
            <Link to={item.to}>
              <Card hoverable className="content-card">
                <Title level={4}>{item.title}</Title>
                <Paragraph type="secondary">{item.desc}</Paragraph>
              </Card>
            </Link>
          </Col>
        ))}
      </Row>
    </Space>
  )
}
