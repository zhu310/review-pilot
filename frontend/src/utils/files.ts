import { message } from 'antd'
import api from '../api'

export function apiDownloadPath(url: string) {
  if (!url) return ''
  return url.startsWith('/api') ? url.slice(4) : url
}

export async function downloadFile(url: string, filename: string) {
  if (!url) {
    message.warning('当前文件没有可下载地址')
    return
  }
  const response = await api.get(apiDownloadPath(url), { responseType: 'blob' })
  const href = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = href
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(href)
}
