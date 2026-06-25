import { List, Space, Tag, Typography } from 'antd'
import type { TaskRule } from '../../types'

const { Text } = Typography

function sourceLabel(source?: string) {
  if (source === 'system_default') return '系统基础检查'
  if (source === 'scene_default') return '场景默认规则'
  if (source === 'suggested') return '系统建议'
  return '管理员自定义规则'
}

export function RuleSummary({ rules }: { rules: TaskRule[] }) {
  return (
    <List
      dataSource={rules}
      locale={{ emptyText: '暂无审核规则' }}
      renderItem={(rule) => (
        <List.Item>
          <Space direction="vertical" size={4} className="page-stack">
            <Space wrap>
              <Text strong>{rule.applicant_message || rule.message || rule.name}</Text>
              <Tag>{sourceLabel(rule.source)}</Tag>
              {rule.source === 'suggested' && !rule.confirmed && <Tag color="orange">待确认</Tag>}
              {!rule.enabled && <Tag>已停用</Tag>}
            </Space>
            <Text type="secondary">{rule.name}</Text>
          </Space>
        </List.Item>
      )}
    />
  )
}
