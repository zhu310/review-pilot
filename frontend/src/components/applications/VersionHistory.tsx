import { List, Tag, Typography } from 'antd'
import { statusTag } from '../../constants/status'
import type { SubmissionVersion } from '../../types'

const { Text } = Typography

export function VersionHistory({ versions }: { versions: SubmissionVersion[] }) {
  return (
    <List
      dataSource={versions}
      locale={{ emptyText: '暂无版本记录' }}
      renderItem={(version) => (
        <List.Item>
          <List.Item.Meta
            title={<span>第 {version.version_no} 版 {statusTag(version.status)}</span>}
            description={<Text type="secondary">{version.created_at}</Text>}
          />
          <div>
            {(version.change_summary || []).slice(0, 2).map((item) => <Tag key={item}>{item}</Tag>)}
          </div>
        </List.Item>
      )}
    />
  )
}
