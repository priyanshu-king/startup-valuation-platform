import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, ArrowLeft, ArrowRight, CalendarClock, FileDown, Plus, Trash2 } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ToolCard, ToolError, ToolMetrics, ToolNotice, ToolPage } from '@/components/workspace/ToolUi'
import { overviewApi, progressApi, saveBlob } from '@/services/api'
import MonthlyProgress from '@/components/workspace/MonthlyProgress'
import { formatDate, loadSettings } from '@/services/userSettings'

const STATUS_LABELS = { not_started: 'Not started', in_progress: 'In progress', done: 'Done' }

function ProgressBar({ value, label }) {
  return (
    <div className="progress-bar" role="progressbar" aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <span style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  )
}

function useDateFormat() {
  const [dateFormat] = useState(() => loadSettings().settings.preferences.dateFormat)
  return (value) => (value ? formatDate(value, dateFormat) : 'No date')
}

function Overview() {
  const fmt = useDateFormat()
  const navigate = useNavigate()
  const [summary, setSummary] = useState(null)
  const [projects, setProjects] = useState(null)
  const [monthly, setMonthly] = useState(null)
  const [error, setError] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    Promise.all([progressApi.summary(), progressApi.listProjects()])
      .then(([s, p]) => { setSummary(s.data); setProjects(p.data) })
      .catch((e) => { setError(e.message); setProjects([]) })
    overviewApi.get().then(({ data }) => setMonthly(data.monthly_progress)).catch(() => setMonthly(null))
  }, [])

  async function create(event) {
    event.preventDefault()
    if (!name.trim()) return
    setBusy(true)
    try {
      const { data } = await progressApi.createProject({ name: name.trim() })
      navigate(`/app/progress/${data.id}`)
    } catch (requestError) {
      setError(requestError.message)
      setBusy(false)
    }
  }

  return (
    <ToolPage eyebrow="PROGRESS TRACKER" title="Progress" description="Projects, milestones and tasks you are working on. Percentages come only from tasks you mark done.">
      <ToolError>{error}</ToolError>
      {summary && (
        <ToolCard title="Across all projects">
          <ToolMetrics items={[
            { label: 'Projects', value: summary.projects },
            { label: 'Tasks done', value: `${summary.stats.done_tasks} / ${summary.stats.total_tasks}` },
            { label: 'Overall completion', value: `${summary.stats.percent_complete}%` },
            { label: 'Overdue tasks', value: summary.stats.overdue_tasks },
          ]} />
          <div className="progress-columns">
            <div>
              <h3><AlertTriangle size={15} /> Overdue</h3>
              {summary.overdue.length === 0 ? <p className="scenario-empty">Nothing overdue.</p> : (
                <ul className="progress-mini-list">
                  {summary.overdue.map((task) => (
                    <li key={task.id}>
                      <Link to={`/app/progress/${task.project_id}`}>{task.title}</Link>
                      <span>{task.project_name} · due {fmt(task.due_date)} · {task.priority}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <h3><CalendarClock size={15} /> Milestones in the next 14 days</h3>
              {summary.upcoming_milestones.length === 0 ? <p className="scenario-empty">No milestones due soon.</p> : (
                <ul className="progress-mini-list">
                  {summary.upcoming_milestones.map((milestone) => (
                    <li key={milestone.id}>
                      <Link to={`/app/progress/${milestone.project_id}`}>{milestone.title}</Link>
                      <span>{milestone.project_name} · due {fmt(milestone.due_date)} · {milestone.percent_complete}% done</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
          {monthly?.some((m) => m.completed || m.due) && (
            <>
              <h3 className="progress-monthly-title">Monthly progress · last 6 months</h3>
              <MonthlyProgress months={monthly} />
            </>
          )}
        </ToolCard>
      )}

      <ToolCard title="Projects" description="Create a project, or track a saved roadmap to generate one with milestones and tasks.">
        <form className="scenario-save-row" onSubmit={create}>
          <label htmlFor="new-project" className="sr-only">New project name</label>
          <input id="new-project" value={name} maxLength={200} placeholder="New project name" onChange={(e) => setName(e.target.value)} />
          <button type="submit" className="workspace-tool-action" disabled={busy || !name.trim()}><Plus size={15} /> Create project</button>
          <Link className="workspace-secondary-button" to="/app/roadmaps">From a roadmap</Link>
        </form>
        {projects === null ? <p role="status">Loading projects…</p> : projects.length === 0 ? (
          <p className="scenario-empty">No projects yet.</p>
        ) : (
          <ul className="scenario-list">
            {projects.map((project) => (
              <li key={project.id}>
                <div className="progress-project-row">
                  <strong><Link to={`/app/progress/${project.id}`}>{project.name}</Link></strong>
                  <span>{project.milestone_count} milestones · {project.stats.done_tasks}/{project.stats.total_tasks} tasks done{project.stats.overdue_tasks ? ` · ${project.stats.overdue_tasks} overdue` : ''}</span>
                  <ProgressBar value={project.stats.percent_complete} label={`${project.name} completion`} />
                </div>
                <Link to={`/app/progress/${project.id}`} className="workspace-inline-link">{project.stats.percent_complete}% <ArrowRight size={14} /></Link>
              </li>
            ))}
          </ul>
        )}
      </ToolCard>
    </ToolPage>
  )
}

function TaskRow({ task, onChange, onDelete, fmt }) {
  const [notes, setNotes] = useState(task.notes)
  const [open, setOpen] = useState(false)
  useEffect(() => setNotes(task.notes), [task.notes])
  return (
    <li className={`progress-task${task.status === 'done' ? ' is-done' : ''}${task.is_overdue ? ' is-overdue' : ''}`}>
      <div className="progress-task__main">
        <input
          type="checkbox"
          checked={task.status === 'done'}
          onChange={(e) => onChange({ status: e.target.checked ? 'done' : 'not_started' })}
          aria-label={`Mark ${task.title} ${task.status === 'done' ? 'not done' : 'done'}`}
        />
        <button type="button" className="progress-task__title" onClick={() => setOpen((v) => !v)} aria-expanded={open}>{task.title}</button>
        {task.is_overdue && <span className="progress-badge progress-badge--overdue">Overdue</span>}
        <select value={task.status} onChange={(e) => onChange({ status: e.target.value })} aria-label={`Status of ${task.title}`}>
          {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <select value={task.priority} onChange={(e) => onChange({ priority: e.target.value })} aria-label={`Priority of ${task.title}`}>
          <option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
        </select>
        <input
          type="date"
          value={task.due_date || ''}
          onChange={(e) => onChange(e.target.value ? { due_date: e.target.value } : { clear_due_date: true })}
          aria-label={`Deadline for ${task.title}`}
        />
        <button type="button" className="workspace-icon-action" onClick={onDelete} aria-label={`Delete ${task.title}`}><Trash2 size={15} /></button>
      </div>
      {open && (
        <div className="progress-task__notes">
          <label htmlFor={`notes-${task.id}`}>Notes</label>
          <textarea id={`notes-${task.id}`} rows={3} maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          <button type="button" className="workspace-secondary-button" disabled={notes === task.notes} onClick={() => onChange({ notes })}>Save notes</button>
          {task.completed_at && <span className="scenario-empty">Completed {fmt(task.completed_at)}</span>}
        </div>
      )}
    </li>
  )
}

function ProjectDetail({ projectId }) {
  const fmt = useDateFormat()
  const navigate = useNavigate()
  const [project, setProject] = useState(null)
  const [error, setError] = useState('')
  const [newMilestone, setNewMilestone] = useState({ title: '', due_date: '' })
  const [newTasks, setNewTasks] = useState({})

  const load = useCallback(async () => {
    try {
      const { data } = await progressApi.getProject(projectId)
      setProject(data)
    } catch (requestError) {
      setError(requestError.status === 404 ? 'This project does not exist or is not yours.' : requestError.message)
    }
  }, [projectId])
  useEffect(() => { load() }, [load])

  async function act(action) {
    setError('')
    try {
      await action()
    } catch (requestError) {
      setError(requestError.message || 'The change could not be saved.')
    }
    await load()
  }

  // Apply a task change locally first so the UI responds instantly; the reload
  // after the request replaces it with server-computed state (or rolls back).
  function updateTask(taskId, patch) {
    const previous = project
    setProject((current) => ({
      ...current,
      milestones: current.milestones.map((m) => ({
        ...m,
        tasks: m.tasks.map((t) => (t.id === taskId ? { ...t, ...patch, ...(patch.clear_due_date ? { due_date: null } : {}) } : t)),
      })),
    }))
    act(() => progressApi.updateTask(taskId, patch)).then(() => {}, () => setProject(previous))
  }

  if (!project) {
    return error
      ? <div className="workspace-page"><ToolError>{error}</ToolError><Link to="/app/progress" className="workspace-inline-link"><ArrowLeft size={15} /> All projects</Link></div>
      : <p role="status">Loading project…</p>
  }

  return (
    <ToolPage eyebrow="PROGRESS TRACKER" title={project.name} description={project.description || 'Track milestones and tasks for this project.'}>
      <Link to="/app/progress" className="workspace-inline-link"><ArrowLeft size={15} /> All projects</Link>
      <ToolError>{error}</ToolError>
      <ToolCard>
        <ToolMetrics items={[
          { label: 'Completion', value: `${project.stats.percent_complete}%`, note: 'Done tasks ÷ all tasks' },
          { label: 'Tasks done', value: `${project.stats.done_tasks} / ${project.stats.total_tasks}` },
          { label: 'In progress', value: project.stats.in_progress_tasks },
          { label: 'Overdue', value: project.stats.overdue_tasks },
        ]} />
        <ProgressBar value={project.stats.percent_complete} label="Project completion" />
        <div className="scenario-save-row" style={{ marginTop: 16 }}>
          {project.roadmap_id && <Link className="workspace-secondary-button" to={`/app/roadmaps/${project.roadmap_id}`}>View roadmap</Link>}
          <button type="button" className="workspace-secondary-button" onClick={() => act(async () => {
            const { data } = await progressApi.downloadPdf(project.id)
            saveBlob(data, `progress-report-${project.id}.pdf`)
          })}><FileDown size={15} /> Progress PDF</button>
          <button type="button" className="workspace-secondary-button" onClick={() => {
            if (!window.confirm(`Delete “${project.name}” with all milestones and tasks? This cannot be undone.`)) return
            act(async () => { await progressApi.deleteProject(project.id); navigate('/app/progress', { replace: true }) })
          }}><Trash2 size={15} /> Delete project</button>
        </div>
      </ToolCard>

      {project.milestones.length === 0 && <ToolNotice>No milestones yet. Add one below.</ToolNotice>}
      {project.milestones.map((milestone) => (
        <ToolCard key={milestone.id} className="progress-milestone">
          <div className="progress-milestone__head">
            <div>
              <h2>{milestone.title}</h2>
              <p>{milestone.notes}</p>
            </div>
            <div className="progress-milestone__meta">
              <label>Due <input type="date" value={milestone.due_date || ''} aria-label={`Due date for ${milestone.title}`}
                onChange={(e) => act(() => progressApi.updateMilestone(milestone.id, e.target.value ? { due_date: e.target.value } : { clear_due_date: true }))} /></label>
              <span>{milestone.stats.done_tasks}/{milestone.stats.total_tasks} done</span>
              <button type="button" className="workspace-icon-action" aria-label={`Delete milestone ${milestone.title}`}
                onClick={() => window.confirm(`Delete milestone “${milestone.title}” and its tasks?`) && act(() => progressApi.deleteMilestone(milestone.id))}><Trash2 size={15} /></button>
            </div>
          </div>
          <ProgressBar value={milestone.stats.percent_complete} label={`${milestone.title} completion`} />
          <ul className="progress-task-list">
            {milestone.tasks.map((task) => (
              <TaskRow key={task.id} task={task} fmt={fmt}
                onChange={(patch) => updateTask(task.id, patch)}
                onDelete={() => window.confirm(`Delete task “${task.title}”?`) && act(() => progressApi.deleteTask(task.id))} />
            ))}
          </ul>
          <form className="scenario-save-row" onSubmit={(e) => {
            e.preventDefault()
            const draft = newTasks[milestone.id] || {}
            if (!draft.title?.trim()) return
            act(async () => {
              await progressApi.addTask(milestone.id, { title: draft.title.trim(), priority: draft.priority || 'medium', due_date: draft.due_date || null })
              setNewTasks((all) => ({ ...all, [milestone.id]: {} }))
            })
          }}>
            <label className="sr-only" htmlFor={`task-${milestone.id}`}>New task for {milestone.title}</label>
            <input id={`task-${milestone.id}`} placeholder="Add a task" maxLength={200} value={newTasks[milestone.id]?.title || ''}
              onChange={(e) => setNewTasks((all) => ({ ...all, [milestone.id]: { ...all[milestone.id], title: e.target.value } }))} />
            <select aria-label="Priority" value={newTasks[milestone.id]?.priority || 'medium'}
              onChange={(e) => setNewTasks((all) => ({ ...all, [milestone.id]: { ...all[milestone.id], priority: e.target.value } }))}>
              <option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
            </select>
            <input type="date" aria-label="Deadline" value={newTasks[milestone.id]?.due_date || ''}
              onChange={(e) => setNewTasks((all) => ({ ...all, [milestone.id]: { ...all[milestone.id], due_date: e.target.value } }))} />
            <button type="submit" className="workspace-secondary-button"><Plus size={15} /> Add task</button>
          </form>
        </ToolCard>
      ))}

      <ToolCard title="Add a milestone">
        <form className="scenario-save-row" onSubmit={(e) => {
          e.preventDefault()
          if (!newMilestone.title.trim()) return
          act(async () => {
            await progressApi.addMilestone(project.id, { title: newMilestone.title.trim(), due_date: newMilestone.due_date || null })
            setNewMilestone({ title: '', due_date: '' })
          })
        }}>
          <label className="sr-only" htmlFor="new-milestone">Milestone title</label>
          <input id="new-milestone" placeholder="Milestone title" maxLength={200} value={newMilestone.title} onChange={(e) => setNewMilestone((m) => ({ ...m, title: e.target.value }))} />
          <input type="date" aria-label="Milestone due date" value={newMilestone.due_date} onChange={(e) => setNewMilestone((m) => ({ ...m, due_date: e.target.value }))} />
          <button type="submit" className="workspace-tool-action"><Plus size={15} /> Add milestone</button>
        </form>
      </ToolCard>
    </ToolPage>
  )
}

export default function ProgressPage() {
  const { projectId } = useParams()
  return projectId ? <ProjectDetail key={projectId} projectId={projectId} /> : <Overview />
}
