import { Space } from 'antd'
import { useCallback, useState } from 'react'
import { useOutletContext, useParams } from 'react-router-dom'
import { getSubmissionDossier } from '../../../api/applications'
import { ApplicationDossierView } from '../../../components/applications/ApplicationDossierView'
import { PageTitle } from '../../../components/common/PageTitle'
import { useAutoRefreshOnFocus } from '../../../hooks/useAutoRefreshOnFocus'
import type { DashboardResponse, SubmissionDossier } from '../../../types'

export function ReviewDetailPage() {
  const { submissionId = '' } = useParams()
  const { refreshDashboard } = useOutletContext<{ dashboard: DashboardResponse | null; refreshDashboard: () => void }>()
  const [dossier, setDossier] = useState<SubmissionDossier | null>(null)

  const load = useCallback(async () => {
    const { data } = await getSubmissionDossier(Number(submissionId))
    setDossier(data)
  }, [submissionId])

  const refresh = useAutoRefreshOnFocus(load)

  const afterReview = async () => {
    await refresh()
    await refreshDashboard()
  }

  if (!dossier) return null
  return (
    <Space direction="vertical" size={16} className="page-stack">
      <PageTitle title="人工审批详情" description={`${dossier.task.title} · ${dossier.student?.name || dossier.submission.student_id || '-'}`} />
      <ApplicationDossierView dossier={dossier} mode="admin" onReviewed={afterReview} />
    </Space>
  )
}
