import { useCallback, useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, Download, FileDown, ListChecks, Save, Trash2 } from 'lucide-react'
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import RoadmapView from '@/components/roadmap/RoadmapView'
import { ToolError, ToolNotice } from '@/components/workspace/ToolUi'
import { exportRoadmapJson } from '@/pages/RoadmapWizardPage'
import { progressApi, roadmapsApi, saveBlob } from '@/services/api'
import { formatDate, loadSettings } from '@/services/userSettings'

function RoadmapList() {
  const [dateFormat] = useState(() => loadSettings().settings.preferences.dateFormat)
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    roadmapsApi.list().then(({ data }) => setItems(data)).catch((e) => { setError(e.message); setItems([]) })
  }, [])
  return (
    <div className="workspace-page">
      <div className="workspace-page__heading">
        <div>
          <p className="workspace-eyebrow">STARTUP ROADMAPS</p>
          <h1>Saved roadmaps</h1>
          <p>Plans you generated and saved. Open one to edit it, track progress or download a PDF.</p>
        </div>
        <Link className="workspace-primary-action" to="/roadmap/new">Build a roadmap <ArrowRight size={16} /></Link>
      </div>
      <ToolError>{error}</ToolError>
      {items === null ? <p role="status">Loading roadmaps…</p> : items.length === 0 ? (
        <section className="workspace-empty-state">
          <div>
            <h2>No saved roadmaps yet</h2>
            <p>Describe your idea in the roadmap builder, review the draft, then choose “Save to my account”.</p>
            <Link to="/roadmap/new" className="workspace-inline-link">Open the roadmap builder <ArrowRight size={15} /></Link>
          </div>
        </section>
      ) : (
        <ul className="scenario-list">
          {items.map((item) => (
            <li key={item.id}>
              <div>
                <strong><Link to={`/app/roadmaps/${item.id}`}>{item.title}</Link></strong>
                <span>{item.phase_count} phases · {item.task_count} tasks · updated {formatDate(item.updated_at, dateFormat)}{item.project_id ? ' · progress tracked' : ''}</span>
              </div>
              <div className="workspace-report-actions">
                <Link to={`/app/roadmaps/${item.id}`}>Open</Link>
                {item.project_id && <Link to={`/app/progress/${item.project_id}`}>Progress</Link>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function RoadmapDetail({ roadmapId }) {
  const location = useLocation()
  const navigate = useNavigate()
  const [record, setRecord] = useState(null)
  const [roadmap, setRoadmap] = useState(null)
  const [project, setProject] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState(location.state?.justSaved ? 'Roadmap saved to your account.' : '')

  const load = useCallback(async () => {
    try {
      const { data } = await roadmapsApi.get(roadmapId)
      setRecord(data)
      setRoadmap(data.content)
      setDirty(false)
      if (data.project_id) {
        const { data: tracked } = await progressApi.getProject(data.project_id)
        setProject(tracked)
      }
    } catch (requestError) {
      setError(requestError.status === 404 ? 'This roadmap does not exist or is not yours.' : requestError.message)
    }
  }, [roadmapId])

  useEffect(() => { load() }, [load])

  const phaseProgress = useMemo(() => (project
    ? Object.fromEntries(project.milestones.map((m) => [m.title, Math.round(m.stats.percent_complete)]))
    : null), [project])

  const edit = (updater) => {
    setRoadmap(updater)
    setDirty(true)
    setMessage('')
  }

  async function run(label, action, success) {
    setBusy(label)
    setError('')
    setMessage('')
    try {
      await action()
      if (success) setMessage(success)
    } catch (requestError) {
      setError(requestError.message || 'The request failed.')
    } finally {
      setBusy('')
    }
  }

  if (error && !record) {
    return (
      <div className="workspace-page">
        <ToolError>{error}</ToolError>
        <Link to="/app/roadmaps" className="workspace-inline-link"><ArrowLeft size={15} /> Back to roadmaps</Link>
      </div>
    )
  }
  if (!roadmap) return <p role="status">Loading roadmap…</p>

  return (
    <div className="workspace-page roadmap-workspace">
      <Link to="/app/roadmaps" className="workspace-inline-link"><ArrowLeft size={15} /> All roadmaps</Link>
      <ToolError>{error}</ToolError>
      {message && <p className="scenario-message" role="status">{message}</p>}
      {dirty && <ToolNotice tone="warning">You have unsaved changes.</ToolNotice>}
      <RoadmapView
        roadmap={roadmap}
        setRoadmap={edit}
        statusLabel={project ? 'Saved · progress tracked' : 'Saved to your account'}
        phaseProgress={phaseProgress}
        notice={project
          ? 'Progress shading comes from tasks you mark done in the progress tracker. Editing this roadmap does not change tracked tasks.'
          : 'Track progress to turn each phase into a milestone and each action into a task you can complete.'}
        actions={(
          <>
            <button type="button" className="roadmap-button roadmap-button--primary" disabled={!dirty || Boolean(busy)}
              onClick={() => run('save', async () => {
                const { data } = await roadmapsApi.update(roadmapId, { title: roadmap.title, inputs: record.inputs, content: roadmap })
                setRecord(data)
                setDirty(false)
              }, 'Changes saved.')}>
              <Save size={15} /> {busy === 'save' ? 'Saving…' : 'Save changes'}
            </button>
            {project
              ? <Link className="roadmap-button roadmap-button--outline" to={`/app/progress/${project.id}`}><ListChecks size={15} /> Open progress</Link>
              : (
                <button type="button" className="roadmap-button roadmap-button--outline" disabled={Boolean(busy) || dirty}
                  title={dirty ? 'Save changes first' : undefined}
                  onClick={() => run('track', async () => {
                    const { data } = await roadmapsApi.track(roadmapId)
                    navigate(`/app/progress/${data.id}`)
                  })}>
                  <ListChecks size={15} /> Track progress
                </button>
              )}
            <button type="button" className="roadmap-button roadmap-button--outline" disabled={Boolean(busy) || dirty}
              onClick={() => run('pdf', async () => {
                const { data } = await roadmapsApi.downloadPdf(roadmapId)
                saveBlob(data, `roadmap-${roadmapId}.pdf`)
              })}>
              <FileDown size={15} /> PDF
            </button>
            <button type="button" className="roadmap-button roadmap-button--outline" onClick={() => exportRoadmapJson(roadmap)}><Download size={15} /> JSON</button>
            <button type="button" className="roadmap-button roadmap-button--outline" disabled={Boolean(busy)}
              onClick={() => {
                if (!window.confirm('Delete this roadmap? Any tracked project and its progress are kept.')) return
                run('delete', async () => {
                  await roadmapsApi.delete(roadmapId)
                  navigate('/app/roadmaps', { replace: true })
                })
              }}>
              <Trash2 size={15} /> Delete
            </button>
          </>
        )}
      />
    </div>
  )
}

function RoadmapProgressRedirect({ roadmapId }) {
  const [target, setTarget] = useState(null)
  useEffect(() => {
    roadmapsApi.get(roadmapId)
      .then(({ data }) => setTarget(data.project_id ? `/app/progress/${data.project_id}` : `/app/roadmaps/${roadmapId}`))
      .catch(() => setTarget('/app/roadmaps'))
  }, [roadmapId])
  return target ? <Navigate to={target} replace /> : <p role="status">Opening progress…</p>
}

export default function RoadmapWorkspacePage({ view = 'list' }) {
  const { roadmapId } = useParams()
  if (view === 'detail') return <RoadmapDetail key={roadmapId} roadmapId={roadmapId} />
  if (view === 'progress') return <RoadmapProgressRedirect roadmapId={roadmapId} />
  return <RoadmapList />
}
