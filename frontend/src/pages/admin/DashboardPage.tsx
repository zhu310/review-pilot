import { Card, Col, Row, Space, Statistic, Typography } from 'antd'
import { Link, useOutletContext } from 'react-router-dom'
import { PageTitle } from '../../components/common/PageTitle'
import type { DashboardResponse } from '../../types'

const { Text } = Typography

export function AdminDashboardPage() {
  const { dashboard, manualCount } = useOutletContext<{ dashboard: DashboardResponse | null; refreshDashboard: () => void; manualCount: number }>()
  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle
        title="管理员首页"
        description="查看任务、申请和人工审批待办摘要。"
      />
      <Row gutter={[16, 16]}>
        {(dashboard?.metrics || []).map((item) => (
          <Col xs={24} sm={12} xl={6} key={item.label}>
            <Card className="metric-card">
              <Statistic title={item.label} value={item.value} />
              <Text type="secondary">{item.trend}</Text>
            </Card>
          </Col>
        ))}
        <Col xs={24} sm={12} xl={6}>
          <Card className="metric-card">
            <Statistic title="待人工审批" value={manualCount} />
            <Link to="/admin/reviews">进入人工审批队列</Link>
          </Card>
        </Col>
      </Row>
    </Space>
  )
}
