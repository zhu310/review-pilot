import { Button, Space } from 'antd'
import { useCallback, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getSubmissionDossier } from '../../api/applications'
import { ApplicationDossierView } from '../../components/applications/ApplicationDossierView'
import { PageTitle } from '../../components/common/PageTitle'
import { canRevise } from '../../constants/status'
import { useAutoRefreshOnFocus } from '../../hooks/useAutoRefreshOnFocus'
import type { SubmissionDossier } from '../../types'

export function ApplicationDetailPage() {
  const { submissionId = '' } = useParams()
  const [dossier, setDossier] = useState<SubmissionDossier | null>(null)

  const load = useCallback(async () => {
    const { data } = await getSubmissionDossier(Number(submissionId))
    setDossier(data)
  }, [submissionId])

  useAutoRefreshOnFocus(load)

  if (!dossier) return null
  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle
        title="申请详情"
        description={dossier.task.title}
        extra={canRevise(dossier.submission.status) ? <Link to={`/student/applications/${dossier.submission.id}/revise`}><Button type="primary">修改并重新提交</Button></Link> : null}
      />
      <ApplicationDossierView dossier={dossier} mode="student" />
    </Space>
  )
}
