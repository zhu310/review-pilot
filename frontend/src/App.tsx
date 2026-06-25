import { Button, Card, ConfigProvider, Form, Input, Radio, Tag, Typography, message } from 'antd'
import { UserOutlined } from '@ant-design/icons'
import { useMemo, useState } from 'react'
import { Navigate, Outlet, RouterProvider, createBrowserRouter, useLocation } from 'react-router-dom'
import api from './api'
import { AuthContext } from './auth'
import { AppHeader } from './layouts/AppHeader'
import { AdminLayout } from './layouts/AdminLayout'
import { StudentLayout } from './layouts/StudentLayout'
import { AdminDashboardPage } from './pages/admin/DashboardPage'
import { TaskListPage } from './pages/admin/tasks/TaskListPage'
import { TaskCreateEntryPage } from './pages/admin/tasks/TaskCreateEntryPage'
import { SceneTaskCreatePage } from './pages/admin/tasks/SceneTaskCreatePage'
import { HistoryTaskCopyPage } from './pages/admin/tasks/HistoryTaskCopyPage'
import { CustomTaskCreatePage } from './pages/admin/tasks/CustomTaskCreatePage'
import { ApplicationArchivePage } from './pages/admin/tasks/ApplicationArchivePage'
import { TaskDetailPage } from './pages/admin/tasks/TaskDetailPage'
import { TaskDraftEditorPage } from './pages/admin/tasks/TaskDraftEditorPage'
import { TaskDraftListPage } from './pages/admin/tasks/TaskDraftListPage'
import { TaskPublishPage } from './pages/admin/tasks/TaskPublishPage'
import { ReviewQueuePage } from './pages/admin/reviews/ReviewQueuePage'
import { ReviewDetailPage } from './pages/admin/reviews/ReviewDetailPage'
import { StudentTaskListPage } from './pages/student/StudentTaskListPage'
import { StudentTaskDetailPage } from './pages/student/StudentTaskDetailPage'
import { ApplicationListPage } from './pages/student/ApplicationListPage'
import { ApplicationDetailPage } from './pages/student/ApplicationDetailPage'
import { ApplicationRevisionPage } from './pages/student/ApplicationRevisionPage'
import type { AuthResponse, UserProfile } from './types'

const { Paragraph, Title } = Typography
const SESSION_USER_KEY = 'campus-agent-user'
const SESSION_TOKEN_KEY = 'campus-agent-token'

type Role = 'admin' | 'student'

function LoginScreen({ onLogin }: { onLogin: (auth: AuthResponse) => void }) {
  const [role, setRole] = useState<Role>('admin')
  const [loading, setLoading] = useState(false)

  const submit = async (values: { email?: string; password?: string }) => {
    setLoading(true)
    try {
      const fallback = role === 'admin'
        ? { email: 'admin@campus.local', password: 'admin123' }
        : { email: 'student@campus.local', password: 'student123' }
      const { data } = await api.post<AuthResponse>('/auth/login', {
        email: values.email || fallback.email,
        password: values.password || fallback.password,
      })
      onLogin(data)
      message.success('登录成功')
    } catch {
      message.error('登录失败，请检查账号或后端服务')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-shell">
      <section className="login-intro">
        <Tag color="blue">Campus Agent</Tag>
        <Title>通用审批任务配置与材料包智能初审平台</Title>
        <Paragraph>
          管理员配置审批任务、模板、字段规则和可信审批策略；申请人提交完整材料包后，系统自动初审、生成补正意见并按风险路由进入复核或自动审批。
        </Paragraph>
        <div className="login-flow">
          {['配置审批', '提交材料包', 'AI 初审补正', '复核或自动通过'].map((item) => <div className="flow-node" key={item}>{item}</div>)}
        </div>
      </section>
      <Card className="login-card">
        <Title level={3}>登录工作台</Title>
        <Paragraph type="secondary">默认账号：admin@campus.local / admin123，student@campus.local / student123。</Paragraph>
        <Form layout="vertical" onFinish={submit}>
          <Form.Item label="账号类型">
            <Radio.Group value={role} onChange={(event) => setRole(event.target.value)}>
              <Radio.Button value="admin">管理员</Radio.Button>
              <Radio.Button value="student">申请人</Radio.Button>
            </Radio.Group>
          </Form.Item>
          <Form.Item label="邮箱" name="email">
            <Input prefix={<UserOutlined />} placeholder={role === 'admin' ? 'admin@campus.local' : 'student@campus.local'} />
          </Form.Item>
          <Form.Item label="密码" name="password">
            <Input.Password placeholder={role === 'admin' ? 'admin123' : 'student123'} />
          </Form.Item>
          <Button type="primary" htmlType="submit" block size="large" loading={loading}>进入系统</Button>
        </Form>
      </Card>
    </div>
  )
}

function RoleRoot({ user }: { user: UserProfile }) {
  const location = useLocation()
  if (location.pathname === '/' || location.pathname === '/admin' || location.pathname === '/student') {
    return <Navigate to={user.role === 'admin' ? '/admin/dashboard' : '/student/tasks'} replace />
  }
  if (user.role === 'admin' && location.pathname.startsWith('/student')) {
    return <Navigate to="/admin/dashboard" replace />
  }
  if (user.role === 'student' && location.pathname.startsWith('/admin')) {
    return <Navigate to="/student/tasks" replace />
  }
  return null
}

function RoleGate({ user, role, children }: { user: UserProfile; role: Role; children: JSX.Element }) {
  if (user.role !== role) {
    return <Navigate to={user.role === 'admin' ? '/admin/dashboard' : '/student/tasks'} replace />
  }
  return children
}

function AuthenticatedApp({ user, onLogout }: { user: UserProfile; onLogout: () => void }) {
  const router = useMemo(() => createBrowserRouter([
    {
      path: '/',
      element: (
        <div className="app-shell">
          <AppHeader user={user} onLogout={onLogout} />
          <Outlet />
        </div>
      ),
      children: [
        { index: true, element: <RoleRoot user={user} /> },
        { path: 'admin', element: <RoleRoot user={user} /> },
        { path: 'student', element: <RoleRoot user={user} /> },
        {
          path: 'admin',
          element: <RoleGate user={user} role="admin"><AdminLayout /></RoleGate>,
          children: [
            { path: 'dashboard', element: <AdminDashboardPage /> },
            { path: 'tasks', element: <TaskListPage /> },
            { path: 'tasks/new', element: <TaskCreateEntryPage /> },
            { path: 'tasks/new/scene', element: <SceneTaskCreatePage /> },
            { path: 'tasks/new/history', element: <HistoryTaskCopyPage /> },
            { path: 'tasks/new/custom', element: <CustomTaskCreatePage /> },
            { path: 'tasks/drafts', element: <TaskDraftListPage /> },
            { path: 'tasks/:taskId', element: <TaskDetailPage /> },
            { path: 'tasks/:taskId/applications/:submissionId', element: <ApplicationArchivePage /> },
            { path: 'tasks/:taskId/edit', element: <TaskDraftEditorPage /> },
            { path: 'tasks/:taskId/publish', element: <TaskPublishPage /> },
            { path: 'reviews', element: <ReviewQueuePage /> },
            { path: 'reviews/:submissionId', element: <ReviewDetailPage /> },
          ],
        },
        {
          path: 'student',
          element: <RoleGate user={user} role="student"><StudentLayout /></RoleGate>,
          children: [
            { path: 'tasks', element: <StudentTaskListPage /> },
            { path: 'tasks/:taskId', element: <StudentTaskDetailPage /> },
            { path: 'applications', element: <ApplicationListPage /> },
            { path: 'applications/:submissionId', element: <ApplicationDetailPage /> },
            { path: 'applications/:submissionId/revise', element: <ApplicationRevisionPage /> },
          ],
        },
        { path: '*', element: <RoleRoot user={user} /> },
      ],
    },
  ]), [user, onLogout])

  return (
    <AuthContext.Provider value={{ user, logout: onLogout }}>
      <RouterProvider router={router} />
    </AuthContext.Provider>
  )
}

export default function App() {
  const [user, setUser] = useState<UserProfile | null>(() => {
    const stored = localStorage.getItem(SESSION_USER_KEY)
    const token = localStorage.getItem(SESSION_TOKEN_KEY)
    if (token) {
      api.defaults.headers.common.Authorization = `Bearer ${token}`
    }
    if (!stored) return null
    try {
      return JSON.parse(stored) as UserProfile
    } catch {
      localStorage.removeItem(SESSION_USER_KEY)
      return null
    }
  })

  const handleLogin = (auth: AuthResponse) => {
    localStorage.setItem(SESSION_USER_KEY, JSON.stringify(auth.user))
    localStorage.setItem(SESSION_TOKEN_KEY, auth.token)
    api.defaults.headers.common.Authorization = `Bearer ${auth.token}`
    setUser(auth.user)
  }

  const handleLogout = () => {
    localStorage.removeItem(SESSION_USER_KEY)
    localStorage.removeItem(SESSION_TOKEN_KEY)
    delete api.defaults.headers.common.Authorization
    setUser(null)
  }

  return (
    <ConfigProvider theme={{ token: { borderRadius: 8, colorPrimary: '#1f5eff', fontFamily: '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif' } }}>
      {user ? <AuthenticatedApp user={user} onLogout={handleLogout} /> : <LoginScreen onLogin={handleLogin} />}
    </ConfigProvider>
  )
}
