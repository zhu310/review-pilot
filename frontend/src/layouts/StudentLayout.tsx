import { Layout, Menu } from 'antd'
import { FileDoneOutlined, ProfileOutlined } from '@ant-design/icons'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'

const { Content, Sider } = Layout
const studentMenuItems = [
  { key: '/student/tasks', path: '/student/tasks', icon: <FileDoneOutlined />, label: '可申请任务' },
  { key: '/student/applications', path: '/student/applications', icon: <ProfileOutlined />, label: '我的申请' },
]

export function StudentLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const selected = location.pathname.startsWith('/student/applications') ? '/student/applications' : '/student/tasks'
  const homeByKey = new Map(studentMenuItems.map((item) => [item.key, item.path]))

  return (
    <Layout>
      <Sider width={224} className="app-sider">
        <Menu
          mode="inline"
          selectedKeys={[selected]}
          onClick={({ key }) => navigate(homeByKey.get(String(key)) || String(key))}
          items={studentMenuItems.map(({ key, icon, label }) => ({ key, icon, label }))}
        />
      </Sider>
      <Content className="app-content">
        <Outlet />
      </Content>
    </Layout>
  )
}
