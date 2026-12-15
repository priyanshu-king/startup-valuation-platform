import { ArrowRight, CircleAlert, Plus, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'

function dayNumber(value) {
  return value ? Math.floor(new Date(`${value}T00:00:00Z`).getTime() / 86_400_000) : null
}

/** Gantt-style timeline: one bar per phase from its first task start to its target date. */
export function RoadmapTimeline({ roadmap, phaseProgress }) {
  const spans = roadmap.phases.map((phase) => {
    const starts = phase.tasks.map((task) => dayNumber(task.startDate)).filter((d) => d !== null)
    const ends = phase.tasks.map((task) => dayNumber(task.targetDate)).filter((d) => d !== null)
    const start = starts.length ? Math.min(...starts) : dayNumber(phase.startDate)
    const end = Math.max(ends.length ? Math.max(...ends) : -Infinity, dayNumber(phase.targetDate) ?? -Infinity)
    return { phase, start, end: Number.isFinite(end) ? end : start }
  }).filter((span) => span.start !== null)
  if (!spans.length) return null
  const min = Math.min(...spans.map((s) => s.start))
  const max = Math.max(...spans.map((s) => s.end), min + 1)
  const range = max - min
  return (
    <section className="roadmap-timeline" aria-label="Roadmap timeline">
      <div className="roadmap-timeline__head">
        <h2>Timeline and milestones</h2>
        <span>{new Date(min * 86_400_000).toISOString().slice(0, 10)} → {new Date(max * 86_400_000).toISOString().slice(0, 10)} · estimates</span>
      </div>
      <ol>
        {spans.map(({ phase, start, end }, index) => {
          const progress = phaseProgress?.[phase.name]
          return (
            <li key={phase.id}>
              <span className="roadmap-timeline__label">{String(index + 1).padStart(2, '0')} {phase.name}</span>
              <span className="roadmap-timeline__track">
                <span
                  className="roadmap-timeline__bar"
                  style={{ left: `${((start - min) / range) * 100}%`, width: `${Math.max(2, ((end - start) / range) * 100)}%` }}
                  title={`${phase.name}: ${phase.milestone}`}
                >
                  {progress != null && <span className="roadmap-timeline__fill" style={{ width: `${progress}%` }} />}
                </span>
                <span className="roadmap-timeline__milestone" style={{ left: `${((end - min) / range) * 100}%` }} aria-hidden="true">◆</span>
              </span>
            </li>
          )
        })}
      </ol>
      <p className="roadmap-timeline__note">Bars span each phase’s task dates; ◆ marks the milestone target.{phaseProgress ? ' Shading shows tasks you have marked done.' : ' Track progress to see completion here.'} Tasks in each phase depend on the previous task.</p>
    </section>
  )
}

/** Simple flow diagram plus a table of suggested components. */
export function ArchitectureDiagram({ architecture }) {
  return (
    <section className="roadmap-architecture" aria-label={architecture.title}>
      <h2>{architecture.title}</h2>
      <p>{architecture.summary}</p>
      <div className="roadmap-architecture__flow" role="img" aria-label={`Flow: ${architecture.flow.join(' to ')}`}>
        {architecture.flow.map((node, index) => (
          <span key={node} className="roadmap-architecture__node-wrap">
            <span className="roadmap-architecture__node">{node}</span>
            {index < architecture.flow.length - 1 && <span className="roadmap-architecture__arrow" aria-hidden="true">→</span>}
          </span>
        ))}
      </div>
      <div className="roadmap-architecture__grid">
        {architecture.components.map((component) => (
          <div key={component.layer}>
            <strong>{component.layer}</strong>
            <span>{component.recommendation}</span>
            <small>{component.rationale}</small>
          </div>
        ))}
      </div>
      <p className="roadmap-architecture__stack"><strong>Suggested starting stack:</strong> {architecture.stack.join(' · ')}</p>
      <p className="roadmap-timeline__note">Tool names are common examples, not endorsements. Check pricing, limits and local rules before committing.</p>
    </section>
  )
}

function RoadmapTask({ task, taskNames, onUpdate, onRemove }) {
  return (
    <article className="roadmap-task-card">
      <div className="roadmap-task-card__top">
        <select
          className={`roadmap-priority roadmap-priority--${task.priority}`}
          value={task.priority}
          onChange={(event) => onUpdate({ priority: event.target.value })}
          aria-label={`Priority for ${task.title}`}
        >
          <option value="high">high priority</option>
          <option value="medium">medium priority</option>
          <option value="low">low priority</option>
        </select>
        <button type="button" className="roadmap-icon-button" onClick={onRemove} aria-label={`Remove ${task.title}`}>
          <Trash2 size={15} />
        </button>
      </div>
      <label className="roadmap-edit-label">
        Task
        <input value={task.title} onChange={(event) => onUpdate({ title: event.target.value })} />
      </label>
      <label className="roadmap-edit-label">
        Instructions
        <textarea value={task.instructions} onChange={(event) => onUpdate({ instructions: event.target.value, description: event.target.value })} rows={3} />
      </label>
      <div className="roadmap-task-meta">
        <span>~{task.estimatedHours} effort hours · estimate</span>
        <label>Target <input type="date" value={task.targetDate || ''} onChange={(event) => onUpdate({ targetDate: event.target.value })} aria-label={`Target date for ${task.title}`} /></label>
      </div>
      <p className="roadmap-task-detail"><strong>Finish when:</strong> {task.completionCriteria}</p>
      <p className="roadmap-task-detail"><strong>Measure:</strong> {task.successMetric}</p>
      <p className="roadmap-task-detail"><strong>Skills/resources:</strong> {(task.requiredSkills || []).join(', ') || '—'}</p>
      <p className="roadmap-task-cost">{task.costNote}</p>
      {task.dependencies?.length > 0 && (
        <p className="roadmap-task-dependency">Depends on: {task.dependencies.map((id) => taskNames[id] ?? id).join(', ')}</p>
      )}
      {task.tool && <Link className="roadmap-task-tool" to={task.tool.href}>{task.tool.label} <ArrowRight size={14} /></Link>}
    </article>
  )
}

export default function RoadmapView({ roadmap, setRoadmap, statusLabel = 'Editable draft · not saved', actions = null, notice = null, phaseProgress = null }) {
  const taskCount = roadmap.tasks.length
  const handleUpdate = (phaseId, taskId, updates) => {
    setRoadmap((current) => {
      const phases = current.phases.map((phase) => phase.id === phaseId
        ? { ...phase, tasks: phase.tasks.map((task) => task.id === taskId ? { ...task, ...updates } : task) }
        : phase)
      return { ...current, phases, tasks: phases.flatMap((phase) => phase.tasks) }
    })
  }
  const handleRemove = (phaseId, taskId) => {
    setRoadmap((current) => {
      const phases = current.phases.map((phase) => phase.id === phaseId
        ? { ...phase, tasks: phase.tasks.filter((task) => task.id !== taskId) }
        : phase)
      const remainingIds = new Set(phases.flatMap((phase) => phase.tasks.map((task) => task.id)))
      const cleanedPhases = phases.map((phase) => ({
        ...phase,
        tasks: phase.tasks.map((task) => ({
          ...task,
          dependencies: task.dependencies.filter((dependency) => remainingIds.has(dependency)),
        })),
      }))
      return { ...current, phases: cleanedPhases, tasks: cleanedPhases.flatMap((phase) => phase.tasks) }
    })
  }
  const handleAdd = (phase) => {
    setRoadmap((current) => {
      const task = {
        id: `custom-${Date.now()}`,
        title: 'Add your next action',
        description: '',
        instructions: '',
        estimatedHours: 0,
        startDate: new Date().toISOString().slice(0, 10),
        targetDate: new Date().toISOString().slice(0, 10),
        dependencies: [],
        priority: 'medium',
        requiredSkills: [],
        costEstimateInr: null,
        costNote: 'Enter costs only when supported by a quote or your own budget assumption.',
        completionCriteria: 'Describe a clear, observable completion condition.',
        successMetric: 'Choose a measure that reflects an actual outcome.',
        status: 'not_started',
        tool: null,
      }
      const phases = current.phases.map((item) => item.id === phase.id
        ? { ...item, tasks: [...item.tasks, task] }
        : item)
      return { ...current, phases, tasks: phases.flatMap((item) => item.tasks) }
    })
  }
  const taskNames = Object.fromEntries(roadmap.tasks.map((task) => [task.id, task.title]))

  return (
    <div className="roadmap-result">
      <div className="roadmap-result__heading">
        <div>
          <p className="roadmap-eyebrow"><span /> {statusLabel}</p>
          <h1>{roadmap.title}</h1>
          <p>{roadmap.categoryLabel} · {roadmap.businessModel} · {roadmap.stage} stage</p>
        </div>
        <div className="roadmap-actions">{actions}</div>
      </div>

      <div className="roadmap-summary-grid">
        <div><span>Plan effort</span><strong>~{roadmap.totalEstimatedHours} hours</strong></div>
        <div><span>At your availability</span><strong>~{roadmap.totalEstimatedWeeks} weeks</strong></div>
        <div><span>Draft actions</span><strong>{taskCount} tasks</strong></div>
        <div><span>Target date estimate</span><strong>{roadmap.targetDate}</strong></div>
      </div>
      {notice && (
        <div className="roadmap-information">
          <CircleAlert size={17} />
          <p>{notice}</p>
        </div>
      )}
      <p className="roadmap-estimate-label" role="note">
        <strong>Suggestions, not guarantees.</strong> Phases, dates, effort hours and the architecture are template-based estimates generated from your inputs (no AI service is used). Review and edit them before you rely on them — they are not predicted business outcomes.
      </p>
      <div className="roadmap-guidance"><strong>Fit for your business:</strong> {roadmap.categoryGuidance}</div>
      <div className="roadmap-guidance"><strong>Stage focus:</strong> {roadmap.stageGuidance}</div>

      <RoadmapTimeline roadmap={roadmap} phaseProgress={phaseProgress} />
      {roadmap.architecture && <ArchitectureDiagram architecture={roadmap.architecture} />}

      <section className="roadmap-plan" aria-label="Generated startup roadmap">
        {roadmap.phases.map((phase, phaseIndex) => (
          <section className="roadmap-phase" key={phase.id}>
            <header className="roadmap-phase__heading">
              <span>{String(phaseIndex + 1).padStart(2, '0')}</span>
              <div><h2>{phase.name}</h2><p>{phase.milestone}</p></div>
              <time dateTime={phase.targetDate}>{phase.targetDate}</time>
              {phaseProgress?.[phase.name] != null && <span className="roadmap-phase__progress">{phaseProgress[phase.name]}% done</span>}
            </header>
            <div className="roadmap-task-list">
              {phase.tasks.map((task) => (
                <RoadmapTask
                  key={task.id}
                  task={task}
                  taskNames={taskNames}
                  onUpdate={(updates) => handleUpdate(phase.id, task.id, updates)}
                  onRemove={() => handleRemove(phase.id, task.id)}
                />
              ))}
              <button type="button" className="roadmap-add-task" onClick={() => handleAdd(phase)}>
                <Plus size={15} /> Add a task to {phase.name.toLowerCase()}
              </button>
            </div>
          </section>
        ))}
      </section>

      <section className="roadmap-assumptions">
        <h2>Assumptions and limits</h2>
        <ul>{roadmap.assumptions.map((assumption) => <li key={assumption}>{assumption}</li>)}</ul>
        <p>{roadmap.costDisclosure}</p>
        <p><strong>Resource note:</strong> {roadmap.resourceGuidance}</p>
        <h3>Risks to review</h3>
        <ul>{roadmap.risks.map((risk) => <li key={risk}>{risk}</li>)}</ul>
      </section>
      <div className="roadmap-related-tools">
        <h2>Use your actual numbers</h2>
        <p>These links open existing tools. A roadmap action or completion never changes financial results automatically.</p>
        <div>
          <Link to="/app/financial-planner">Financial planner <ArrowRight size={14} /></Link>
          <Link to="/app/runway">Runway calculator <ArrowRight size={14} /></Link>
          <Link to="/valuation">Recalculate valuation <ArrowRight size={14} /></Link>
          <Link to="/app/reports">Report history <ArrowRight size={14} /></Link>
        </div>
      </div>
    </div>
  )
}

