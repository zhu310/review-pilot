import { Space, Typography } from 'antd'
import type { ReactNode } from 'react'

const { Paragraph, Title } = Typography

export function PageTitle({ title, description, extra }: { title: string; description?: string; extra?: ReactNode }) {
  return (
    <div className="page-title-row">
      <div>
        <Title level={2}>{title}</Title>
        {description && <Paragraph type="secondary">{description}</Paragraph>}
      </div>
      {extra && <Space>{extra}</Space>}
    </div>
  )
}
