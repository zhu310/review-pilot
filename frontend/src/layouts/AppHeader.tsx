import { Avatar, Button, Space, Tag, Typography } from 'antd'
import { LogoutOutlined, SafetyCertificateOutlined, UserOutlined } from '@ant-design/icons'
import type { UserProfile } from '../types'

const { Text } = Typography

export function AppHeader({ user, onLogout }: { user: UserProfile; onLogout: () => void }) {
  return (
    <header className="app-header">
      <div className="brand">
        <SafetyCertificateOutlined />
        <span>Campus Agent</span>
      </div>
      <Space className="header-user">
        <Tag color={user.role === 'admin' ? 'blue' : 'green'}>{user.role === 'admin' ? '管理员' : '申请人'}</Tag>
        <Avatar icon={<UserOutlined />} />
        <Text>{user.name}</Text>
        <Button icon={<LogoutOutlined />} onClick={onLogout}>退出</Button>
      </Space>
    </header>
  )
}
