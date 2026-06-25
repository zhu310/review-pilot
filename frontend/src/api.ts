// 前端统一的 Axios 实例，集中配置后端 API 基础地址。
import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8002/api',
})

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('campus-agent-token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

export default api
