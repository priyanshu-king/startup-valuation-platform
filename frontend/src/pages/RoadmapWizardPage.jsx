import { cloneElement, useEffect, useId, useState } from 'react'
import RoadmapView from '@/components/roadmap/RoadmapView'
import { useAuth } from '@/contexts/AuthContext'
import { roadmapsApi } from '@/services/api'
import { ArrowLeft, ArrowRight, Check, CircleAlert, Download, Printer, RotateCcw, Save } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { generateRoadmap } from '@/services/roadmapGenerator'
import { ROADMAP_EXAMPLES } from '@/services/roadmapExamples'

const STEPS = ['Idea', 'Stage & audience', 'Time & resources']
const CATEGORY_OPTIONS = [
  ['saas', 'SaaS or web application'],
  ['mobile_app', 'Mobile app'],
  ['marketplace', 'Marketplace'],
  ['ecommerce', 'E-commerce'],
  ['local_service', 'Local service business'],
  ['consulting', 'Consulting or professional service'],
  ['other', 'Other business'],
]

const INITIAL_VALUES = {
  idea: '',
  targetCustomers: '',
  category: '',
  businessModel: '',
  geography: '',
  budgetInr: '',
  hoursPerWeek: '6',
  stage: 'idea',
  teamSize: '',
  skills: '',
  launchTimeline: '',
  background: '',
  industry: '',
}

function Field({ label, optional = false, hint, children }) {
  const id = useId()
  return (
    <div className="roadmap-field">
      <label htmlFor={id}>{label}{optional && <span> · Optional</span>}</label>
      {cloneElement(children, { id })}
      {hint && <p>{hint}</p>}
    </div>
  )
}

export function exportRoadmapJson(roadmap) {
  const blob = new Blob([JSON.stringify(roadmap, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${roadmap.title.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').toLowerCase() || 'roadmap'}.json`
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function RoadmapWizardPage() {
  const [searchParams] = useSearchParams()
  const example = ROADMAP_EXAMPLES.find((item) => item.category === searchParams.get('example'))
  const [values, setValues] = useState(INITIAL_VALUES)
  const [step, setStep] = useState(0)
  const [error, setError] = useState('')
  const [roadmap, setRoadmap] = useState(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const { user } = useAuth()
  const navigate = useNavigate()

  useEffect(() => {
    setValues({
      ...INITIAL_VALUES,
      ...(example ? {
      idea: example.idea,
      targetCustomers: example.customers,
      category: example.category,
      businessModel: example.category === 'consulting' || example.category === 'local_service' ? 'service' : '',
      } : {}),
    })
    setStep(0)
    setError('')
    setRoadmap(null)
  }, [example])

  const update = (key, value) => setValues((current) => ({ ...current, [key]: value }))
  const stepError = () => {
    if (step === 0) {
      if (values.idea.trim().length < 20) return 'Add at least 20 characters about the idea so the plan has enough context.'
      if (!values.category) return 'Choose the business type that best fits your idea.'
    }
    if (step === 1 && !values.stage) return 'Choose the stage that best describes your business today.'
    if (step === 2) {
      const hours = Number(values.hoursPerWeek)
      if (!Number.isFinite(hours) || hours < 1 || hours > 80) return 'Enter between 1 and 80 available hours per week.'
      const team = Number(values.teamSize)
      if (values.teamSize !== '' && (!Number.isInteger(team) || team < 1 || team > 1000)) return 'Enter a whole team size from 1 to 1,000 or leave it blank.'
      if (values.budgetInr !== '' && (!Number.isFinite(Number(values.budgetInr)) || Number(values.budgetInr) < 0)) return 'Starting budget must be a non-negative INR amount.'
    }
    return ''
  }
  const next = () => {
    const message = stepError()
    if (message) {
      setError(message)
      return
    }
    setError('')
    setStep((current) => Math.min(current + 1, STEPS.length - 1))
  }
  const build = (event) => {
    event.preventDefault()
    const message = stepError()
    if (message) {
      setError(message)
      return
    }
    try {
      setRoadmap(generateRoadmap(values))
      setError('')
    } catch (generationError) {
      setError(generationError.message)
    }
  }
  const startOver = () => {
    setRoadmap(null)
    setStep(0)
    setError('')
  }

  const save = async () => {
    setSaving(true)
    setSaveError('')
    try {
      const { data } = await roadmapsApi.create({ title: roadmap.title, inputs: values, content: roadmap })
      navigate(`/app/roadmaps/${data.id}`, { state: { justSaved: true } })
    } catch (requestError) {
      setSaveError(requestError.message || 'The roadmap could not be saved.')
      setSaving(false)
    }
  }

  if (roadmap) return (
    <main className="roadmap-builder roadmap-builder--result">
      {saveError && <div className="roadmap-form-error" role="alert"><CircleAlert size={17} />{saveError}</div>}
      <RoadmapView
        roadmap={roadmap}
        setRoadmap={setRoadmap}
        statusLabel={user ? 'Editable draft · not saved yet' : 'Editable draft · sign in to save'}
        notice={user
          ? 'Edit anything below, then save it to your account to keep it, track progress and download a PDF. Task completion is never inferred.'
          : 'This draft lives only in this page until you sign in and save it. Task completion is never inferred.'}
        actions={(
          <>
            {user
              ? <button type="button" className="roadmap-button roadmap-button--primary" onClick={save} disabled={saving}><Save size={15} /> {saving ? 'Saving…' : 'Save to my account'}</button>
              : <Link className="roadmap-button roadmap-button--primary" to="/login" state={{ from: { pathname: '/roadmap/new' } }}>Sign in to save</Link>}
            <button type="button" className="roadmap-button roadmap-button--outline" onClick={() => exportRoadmapJson(roadmap)}><Download size={15} /> Export JSON</button>
            <button type="button" className="roadmap-button roadmap-button--outline" onClick={() => window.print()}><Printer size={15} /> Print</button>
            <button type="button" className="roadmap-button roadmap-button--outline" onClick={startOver}><RotateCcw size={15} /> Start over</button>
          </>
        )}
      />
    </main>
  )

  return (
    <main className="roadmap-builder">
      <Link to="/roadmap" className="roadmap-back-link"><ArrowLeft size={15} /> Roadmap overview</Link>
      <div className="roadmap-builder__intro">
        <p className="roadmap-eyebrow"><span /> Build your plan</p>
        <h1>Start with what you know.</h1>
        <p>Answer a few useful questions. Skip anything you are unsure about; the plan will call out missing information instead of making it up.</p>
      </div>
      <div className="roadmap-stepper" aria-label={`Step ${step + 1} of ${STEPS.length}`}>
        {STEPS.map((label, index) => (
          <div key={label} className={`roadmap-step${index === step ? ' is-active' : ''}${index < step ? ' is-done' : ''}`}>
            <span>{index < step ? <Check size={15} /> : index + 1}</span><b>{label}</b>
          </div>
        ))}
      </div>

      <form className="roadmap-form" onSubmit={step === STEPS.length - 1 ? build : (event) => { event.preventDefault(); next() }}>
        {error && <div className="roadmap-form-error" role="alert"><CircleAlert size={17} />{error}</div>}
        {step === 0 && (
          <section className="roadmap-form-step">
            <h2>Describe the idea</h2>
            <p>Tell us what you hope to offer and whose problem it might solve. Plain language is enough.</p>
            <Field label="Your business idea" hint="At least 20 characters. Avoid confidential details.">
              <textarea maxLength={2000} rows={5} value={values.idea} onChange={(event) => update('idea', event.target.value)} placeholder="I want to help [customer] solve [problem] by offering…" />
            </Field>
            <div className="roadmap-field-grid">
              <Field label="Business type">
                <select value={values.category} onChange={(event) => update('category', event.target.value)}>
                  <option value="">Choose a business type</option>
                  {CATEGORY_OPTIONS.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
                </select>
              </Field>
              <Field label="Business model" optional hint="Choose what best describes how you expect to earn revenue.">
                <select value={values.businessModel} onChange={(event) => update('businessModel', event.target.value)}>
                  <option value="">Not sure yet</option>
                  <option value="subscription">Subscription</option>
                  <option value="one_time">One-time sales</option>
                  <option value="commission">Commission or marketplace fee</option>
                  <option value="product_sales">Product sales</option>
                  <option value="service">Service fees</option>
                  <option value="other">Other or undecided</option>
                </select>
              </Field>
              <Field label="Industry" optional hint="For example education, food, logistics.">
                <input maxLength={120} value={values.industry} onChange={(event) => update('industry', event.target.value)} placeholder="e.g. Education" />
              </Field>
              <Field label="Target customers" optional hint="If unsure, leave this blank; the plan will flag it for research.">
                <input maxLength={300} value={values.targetCustomers} onChange={(event) => update('targetCustomers', event.target.value)} placeholder="e.g. Independent tutors in my city" />
              </Field>
            </div>
          </section>
        )}

        {step === 1 && (
          <section className="roadmap-form-step">
            <h2>Set the context</h2>
            <p>These details make the tasks more relevant. You can skip the geography if you are still exploring.</p>
            <div className="roadmap-field-grid">
              <Field label="Current stage">
                <select required value={values.stage} onChange={(event) => update('stage', event.target.value)}>
                  <option value="idea">Idea — exploring the opportunity</option>
                  <option value="validation">Validation — talking to customers</option>
                  <option value="mvp">MVP — testing a first offer</option>
                  <option value="launched">Launched — serving customers</option>
                  <option value="growing">Growing — improving what works</option>
                </select>
              </Field>
              <Field label="Target geography" optional hint="Location affects rules, costs, and customer channels; none are assumed when blank.">
                <input maxLength={200} value={values.geography} onChange={(event) => update('geography', event.target.value)} placeholder="e.g. Bengaluru, India" />
              </Field>
            </div>
            <div className="roadmap-stage-note">
              <CircleAlert size={16} />
              <p>The plan will not mark work complete based on your stage selection. Review each task and count it as done only if you have actually completed it.</p>
            </div>
          </section>
        )}

        {step === 2 && (
          <section className="roadmap-form-step">
            <h2>Plan around your resources</h2>
            <p>Time estimates are planning assumptions. We leave costs blank unless you provide your own budget.</p>
            <div className="roadmap-field-grid">
              <Field label="Available time each week" hint="Used to estimate dates, not to judge progress. The form starts with a 6-hour/week assumption; adjust it to fit your schedule.">
                <input type="number" min="1" max="80" step="1" value={values.hoursPerWeek} onChange={(event) => update('hoursPerWeek', event.target.value)} />
              </Field>
              <Field label="Starting budget (INR)" optional hint="An amount you enter is treated as your assumption, not a verified balance.">
                <input type="number" min="0" step="1000" value={values.budgetInr} onChange={(event) => update('budgetInr', event.target.value)} placeholder="Leave blank if unknown" />
              </Field>
              <Field label="Team size" optional hint="Include yourself if working alone.">
                <input type="number" min="1" max="1000" step="1" value={values.teamSize} onChange={(event) => update('teamSize', event.target.value)} />
              </Field>
              <Field label="Your background" optional hint="Shapes the suggested architecture: no-code first for non-technical founders.">
                <select value={values.background} onChange={(event) => update('background', event.target.value)}>
                  <option value="">Prefer not to say</option>
                  <option value="technical">Technical — I can build software</option>
                  <option value="non_technical">Non-technical — I would use no-code or hire help</option>
                </select>
              </Field>
              <Field label="Skills already available" optional hint="The generated plan will note these; it will not assume someone is assigned.">
                <input maxLength={500} value={values.skills} onChange={(event) => update('skills', event.target.value)} placeholder="e.g. Design, sales, bookkeeping" />
              </Field>
              <Field label="Preferred launch timeline" optional hint="Your target is compared with the estimated plan dates.">
                <select value={values.launchTimeline} onChange={(event) => update('launchTimeline', event.target.value)}>
                  <option value="">Not sure yet</option>
                  <option value="within 1 month">Within 1 month</option>
                  <option value="1-3 months">1–3 months</option>
                  <option value="3-6 months">3–6 months</option>
                  <option value="6-12 months">6–12 months</option>
                  <option value="more than 12 months">More than 12 months</option>
                </select>
              </Field>
            </div>
            <div className="roadmap-review-box">
              <strong>Before generating</strong>
              <p>{values.category ? CATEGORY_OPTIONS.find(([value]) => value === values.category)?.[1] : 'Business type not selected'} · {values.stage} stage · {values.hoursPerWeek || '—'} hours/week</p>
              <span>You can edit the draft, then save it to your account (sign-in required) to track progress and download a PDF.</span>
            </div>
          </section>
        )}

        <div className="roadmap-form-actions">
          {step > 0
            ? <button className="roadmap-button roadmap-button--outline" type="button" onClick={() => { setError(''); setStep((current) => current - 1) }}><ArrowLeft size={15} /> Back</button>
            : <Link className="roadmap-text-link" to="/roadmap">Cancel</Link>}
          {step < STEPS.length - 1
            ? <button className="roadmap-button roadmap-button--primary" type="submit">Continue <ArrowRight size={16} /></button>
            : <button className="roadmap-button roadmap-button--primary" type="submit">Generate editable plan <ArrowRight size={16} /></button>}
        </div>
      </form>
    </main>
  )
}
