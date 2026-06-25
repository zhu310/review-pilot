import { Badge, Layout, Menu } from 'antd'
import {
  DashboardOutlined,
  EditOutlined,
  FileDoneOutlined,
  FileSearchOutlined,
  PlusOutlined,
} from '@ant-design/icons'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useCallback, useMemo, useState } from 'react'
import { getAdminDashboard } from '../api/dashboard'
import { useAutoRefreshOnFocus } from '../hooks/useAutoRefreshOnFocus'
import type { DashboardResponse } from '../types'

const { Content, Sider } = Layout
const adminMenuItems = [
  { key: '/admin/dashboard', path: '/admin/dashboard', icon: <DashboardOutlined />, label: '首页' },
  { key: '/admin/tasks', path: '/admin/tasks', icon: <FileDoneOutlined />, label: '任务管理' },
  { key: '/admin/tasks/new', path: '/admin/tasks/new', icon: <PlusOutlined />, label: '新建任务' },
  { key: '/admin/tasks/drafts', path: '/admin/tasks/drafts', icon: <EditOutlined />, label: '草稿箱' },
  { key: '/admin/reviews', path: '/admin/reviews', icon: <FileSearchOutlined />, label: '人工审批' },
]

function selectedKey(pathname: string) {
  if (pathname.startsWith('/admin/tasks/new')) return '/admin/tasks/new'
  if (pathname.startsWith('/admin/tasks/drafts')) return '/admin/tasks/drafts'
  if (pathname.startsWith('/admin/tasks')) return '/admin/tasks'
  if (pathname.startsWith('/admin/reviews')) return '/admin/reviews'
  return '/admin/dashboard'
}

export function AdminLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null)

  const loadDashboard = useCallback(async () => {
    const { data } = await getAdminDashboard()
    setDashboard(data)
  }, [])

  useAutoRefreshOnFocus(loadDashboard)

  const manualCount = useMemo(
    () => (dashboard?.tasks || []).reduce((sum, task) => sum + task.manual_review_count, 0),
    [dashboard],
  )
  const draftCount = useMemo(
    () => (dashboard?.tasks || []).filter((task) => task.status === 'draft').length,
    [dashboard],
  )
  const menuItems = adminMenuItems.map((item) => ({
    key: item.key,
    icon: item.icon,
    label: item.key === '/admin/tasks/drafts'
      ? <Badge size="small" count={draftCount} offset={[8, -2]}>{item.label}</Badge>
      : item.key === '/admin/reviews'
        ? <Badge size="small" count={manualCount} offset={[8, -2]}>{item.label}</Badge>
        : item.label,
  }))
  const homeByKey = new Map(adminMenuItems.map((item) => [item.key, item.path]))

  return (
    <Layout>
      <Sider width={224} className="app-sider">
        <Menu
          mode="inline"
          selectedKeys={[selectedKey(location.pathname)]}
          onClick={({ key }) => navigate(homeByKey.get(String(key)) || String(key))}
          items={menuItems}
        />
      </Sider>
      <Content className="app-content">
        <Outlet context={{ dashboard, refreshDashboard: loadDashboard, manualCount }} />
      </Content>
    </Layout>
  )
}
