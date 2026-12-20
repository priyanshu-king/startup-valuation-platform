import { useCallback, useEffect, useRef, useState } from 'react'
import { Download, KeyRound, LogOut, MonitorSmartphone, Trash2, Upload, UserRound } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '@/contexts/AuthContext'
import { accountApi, paymentsApi, saveBlob } from '@/services/api'
import { formatInr } from '@/services/currency'
import { planDisplayName, statusLabel } from '@/services/payments'
import {
  applyTheme, CURRENCIES, DATE_FORMATS, formatDate, formatDateTime, fromServerPreferences, INDUSTRIES, STAGES,
  saveSettings, toServerPreferences, validateSettings,
} from '@/services/userSettings'
import InsightSettingsCard from './InsightSettingsCard'
import { ToolCard, ToolError, ToolNotice, ToolPage } from './ToolUi'

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const INDUSTRY_LABELS = { saas: 'SaaS', marketplace: 'Marketplace', ecommerce: 'E-commerce', fintech: 'Fintech', edtech: 'Edtech', healthtech: 'Healthtech', other: 'Other' }
const STAGE_LABELS = { idea: 'Idea', pre_seed: 'Pre-seed', seed: 'Seed', series_a: 'Series A', series_b: 'Series B', series_c_plus: 'Series C+' }
const SECTIONS = [['account', 'Account'], ['preferences', 'Preferences'], ['workspace', 'Workspace'], ['security', 'Security'], ['notifications', 'Notifications'], ['plan', 'Plan'], ['privacy', 'Privacy']]

function Field({ id, label, hint, children }) {
  return (
    <div className="workspace-tool-field">
      <label htmlFor={id}>{label}</label>
      {children}
      {hint && <p>{hint}</p>}
    </div>
  )
}

function Status({ message, error }) {
  return (
    <>
      <ToolError>{error}</ToolError>
      {message && <p className="scenario-message" role="status">{message}</p>}
    </>
  )
}

/** Small helper so each card has its own busy/error/message state. */
function useAction() {
  const [state, setState] = useState({ busy: false, error: '', message: '' })
  const run = useCallback(async (action, success) => {
    setState({ busy: true, error: '', message: '' })
    try {
      await action()
      setState({ busy: false, error: '', message: success || '' })
      return true
    } catch (requestError) {
      setState({ busy: false, error: requestError.message || 'The change could not be saved.', message: '' })
      return false
    }
  }, [])
  return [state, run, setState]
}

function describeAgent(agent) {
  if (!agent) return 'Unknown device'
  const browser = /Edg\//.test(agent) ? 'Edge' : /Chrome\//.test(agent) ? 'Chrome' : /Firefox\//.test(agent) ? 'Firefox' : /Safari\//.test(agent) ? 'Safari' : 'Browser'
  const os = /Windows/.test(agent) ? 'Windows' : /Android/.test(agent) ? 'Android' : /iPhone|iPad/.test(agent) ? 'iOS' : /Mac OS/.test(agent) ? 'macOS' : /Linux/.test(agent) ? 'Linux' : 'Unknown OS'
  return `${browser} on ${os}`
}

function AccountSection({ account, setAccount, dateFormat }) {
  const { updateUser } = useAuth()
  const [name, setName] = useState(account.display_name || '')
  const [state, run] = useAction()
  const [photoState, runPhoto, setPhotoState] = useAction()
  const fileRef = useRef(null)

  const onFile = (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      setPhotoState({ busy: false, error: 'Choose a PNG, JPEG or WebP image.', message: '' })
      return
    }
    if (file.size > 256 * 1024) {
      setPhotoState({ busy: false, error: 'The image must be 256 KB or smaller.', message: '' })
      return
    }
    const reader = new FileReader()
    reader.onload = () => runPhoto(async () => {
      const { data } = await accountApi.setAvatar(reader.result)
      setAccount(data)
    }, 'Profile photo updated.')
    reader.readAsDataURL(file)
  }

  return (
    <ToolCard title="Account" description="Your profile details. Your email is your sign-in and cannot be changed here yet.">
      <div className="settings-avatar-row">
        <div className="settings-avatar" aria-hidden={!account.avatar_data_url}>
          {account.avatar_data_url ? <img src={account.avatar_data_url} alt="Your profile" /> : <UserRound size={30} />}
        </div>
        <div className="scenario-save-row">
          <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" id="avatar-file" onChange={onFile} />
          <button type="button" className="workspace-secondary-button" onClick={() => fileRef.current?.click()} disabled={photoState.busy}><Upload size={15} /> Upload photo</button>
          {account.avatar_data_url && (
            <button type="button" className="workspace-secondary-button" disabled={photoState.busy}
              onClick={() => runPhoto(async () => { const { data } = await accountApi.removeAvatar(); setAccount(data) }, 'Photo removed.')}>Remove</button>
          )}
        </div>
      </div>
      <p className="scenario-empty">PNG, JPEG or WebP, up to 256 KB.</p>
      <Status {...photoState} />
      <form onSubmit={(event) => {
        event.preventDefault()
        run(async () => {
          const { data } = await accountApi.updateProfile({ display_name: name })
          setAccount(data)
          updateUser({ display_name: data.display_name })
        }, 'Name saved.')
      }}>
        <div className="workspace-tool-grid workspace-tool-grid--two">
          <Field id="settings-name" label="Name"><input id="settings-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="Your name" /></Field>
          <Field id="settings-email" label="Email"><input id="settings-email" value={account.email} readOnly /></Field>
        </div>
        <p className="scenario-empty">Member since {formatDate(account.created_at, dateFormat)} · account #{account.id}</p>
        <Status {...state} />
        <button type="submit" className="workspace-tool-action" disabled={state.busy || name === (account.display_name || '')}>Save name</button>
      </form>
    </ToolCard>
  )
}

function PreferencesSection({ settings, setSettings, onSave, state }) {
  const p = settings.preferences
  const set = (key, value) => setSettings((s) => ({ ...s, preferences: { ...s.preferences, [key]: value } }))
  return (
    <ToolCard title="Preferences" description="Saved to your account and applied on every device you sign in from.">
      <div className="workspace-tool-grid">
        <Field id="pref-currency" label="Display currency" hint="Changes labels and formatting only. No currency conversion is applied; valuations stay in INR crore.">
          <select id="pref-currency" value={p.currency} onChange={(e) => set('currency', e.target.value)}>{CURRENCIES.map((c) => <option key={c}>{c}</option>)}</select>
        </Field>
        <Field id="pref-fy" label="Financial year starts in" hint="Recorded with your account for reports and exports.">
          <select id="pref-fy" value={p.financialYearStartMonth} onChange={(e) => set('financialYearStartMonth', Number(e.target.value))}>{MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select>
        </Field>
        <Field id="pref-date" label="Date format">
          <select id="pref-date" value={p.dateFormat} onChange={(e) => set('dateFormat', e.target.value)}>{DATE_FORMATS.map((f) => <option key={f}>{f}</option>)}</select>
        </Field>
        <Field id="pref-forecast" label="Default forecast length">
          <select id="pref-forecast" value={p.forecastMonths} onChange={(e) => set('forecastMonths', Number(e.target.value))}><option value={12}>12 months</option><option value={24}>24 months</option></select>
        </Field>
      </div>
      <ToolNotice>Email notifications are not available yet, so there are no notification settings to change.</ToolNotice>
      <Status {...state} />
      <button type="button" className="workspace-tool-action" onClick={onSave} disabled={state.busy}>Save preferences</button>
    </ToolCard>
  )
}

function WorkspaceSection({ settings, setSettings, onSave, state, insights }) {
  const w = settings.workspace
  const a = settings.preferences.defaultAssumptions
  const setW = (key, value) => setSettings((s) => ({ ...s, workspace: { ...s.workspace, [key]: value } }))
  const setA = (key, value) => setSettings((s) => ({ ...s, preferences: { ...s.preferences, defaultAssumptions: { ...s.preferences.defaultAssumptions, [key]: value } } }))
  const [exportState, runExport] = useAction()
  const [deleteState, runDelete] = useAction()
  const [confirm, setConfirm] = useState('')
  return (
    <>
      <ToolCard title="Startup profile and default assumptions" description="Defaults pre-fill the financial planner and runway calculator. You can still change them per scenario.">
        <div className="workspace-tool-grid">
          <Field id="ws-company" label="Company name"><input id="ws-company" maxLength={120} value={w.companyName} onChange={(e) => setW('companyName', e.target.value)} /></Field>
          <Field id="ws-industry" label="Industry"><select id="ws-industry" value={w.industry} onChange={(e) => setW('industry', e.target.value)}>{INDUSTRIES.map((i) => <option key={i} value={i}>{INDUSTRY_LABELS[i]}</option>)}</select></Field>
          <Field id="ws-stage" label="Stage"><select id="ws-stage" value={w.stage} onChange={(e) => setW('stage', e.target.value)}>{STAGES.map((i) => <option key={i} value={i}>{STAGE_LABELS[i]}</option>)}</select></Field>
          <Field id="ws-website" label="Website"><input id="ws-website" maxLength={200} value={w.website} placeholder="https://" onChange={(e) => setW('website', e.target.value)} /></Field>
          <Field id="ws-rev" label="Default monthly revenue growth (%)"><input id="ws-rev" type="number" min={-100} max={1000} step="any" value={a.revenueGrowthPercent} onChange={(e) => setA('revenueGrowthPercent', e.target.value)} /></Field>
          <Field id="ws-exp" label="Default monthly expense growth (%)"><input id="ws-exp" type="number" min={-100} max={1000} step="any" value={a.expenseGrowthPercent} onChange={(e) => setA('expenseGrowthPercent', e.target.value)} /></Field>
          <Field id="ws-spread" label="Default scenario spread (pts)"><input id="ws-spread" type="number" min={0} max={100} step="any" value={a.scenarioSpreadPercent} onChange={(e) => setA('scenarioSpreadPercent', e.target.value)} /></Field>
        </div>
        <Status {...state} />
        <button type="button" className="workspace-tool-action" onClick={onSave} disabled={state.busy}>Save workspace</button>
      </ToolCard>

      <InsightSettingsCard initialInsights={insights} />

      <ToolCard title="Your data" description="Download everything you have saved, or clear the workspace while keeping your account.">
        <button type="button" className="workspace-secondary-button" disabled={exportState.busy}
          onClick={() => runExport(async () => { const { data } = await accountApi.exportData(); saveBlob(data, 'startup-valuation-export.json') }, 'Export downloaded.')}>
          <Download size={15} /> Export all data (JSON)
        </button>
        <Status {...exportState} />
        <div className="settings-danger">
          <h3>Delete workspace</h3>
          <p>Permanently deletes all valuations, reports, scenarios, roadmaps, readiness checklists and progress data. Your account and preferences remain. This cannot be undone.</p>
          <label htmlFor="ws-confirm">Type DELETE to confirm</label>
          <div className="scenario-save-row">
            <input id="ws-confirm" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" />
            <button type="button" className="settings-danger-button" disabled={confirm !== 'DELETE' || deleteState.busy}
              onClick={() => runDelete(async () => {
                const { data } = await accountApi.deleteWorkspace()
                setConfirm('')
                const total = Object.values(data.deleted).reduce((sum, n) => sum + n, 0)
                setSettings((s) => ({ ...s, workspace: { companyName: '', industry: 'other', stage: 'idea', website: '' } }))
                return total
              }, 'Workspace deleted. Your account remains.')}>
              <Trash2 size={15} /> Delete workspace
            </button>
          </div>
          <Status {...deleteState} />
        </div>
      </ToolCard>
    </>
  )
}

function SecuritySection({ dateFormat }) {
  const navigate = useNavigate()
  const { logout, clearLocal } = useAuth()
  const [passwords, setPasswords] = useState({ current: '', next: '', confirm: '' })
  const [pwState, runPw, setPwState] = useAction()
  const [sessions, setSessions] = useState(null)
  const [sessionState, runSession] = useAction()
  const [deletePassword, setDeletePassword] = useState('')
  const [deleteState, runDelete] = useAction()

  const loadSessions = useCallback(() => accountApi.sessions().then(({ data }) => setSessions(data)).catch(() => setSessions([])), [])
  useEffect(() => { loadSessions() }, [loadSessions])

  const changePassword = (event) => {
    event.preventDefault()
    if (passwords.next.length < 12) return setPwState({ busy: false, error: 'Use at least 12 characters for the new password.', message: '' })
    if (passwords.next !== passwords.confirm) return setPwState({ busy: false, error: 'The new passwords do not match.', message: '' })
    return runPw(async () => {
      const { data } = await accountApi.changePassword({ current_password: passwords.current, new_password: passwords.next })
      setPasswords({ current: '', next: '', confirm: '' })
      await loadSessions()
      setPwState((s) => s) // keep
      return data
    }, 'Password changed. Other sessions were signed out.')
  }

  return (
    <>
      <ToolCard title="Change password" description="Changing your password signs out every other device.">
        <form onSubmit={changePassword}>
          <div className="workspace-tool-grid">
            <Field id="pw-current" label="Current password"><input id="pw-current" type="password" autoComplete="current-password" value={passwords.current} onChange={(e) => setPasswords((p) => ({ ...p, current: e.target.value }))} required /></Field>
            <Field id="pw-new" label="New password" hint="At least 12 characters."><input id="pw-new" type="password" autoComplete="new-password" minLength={12} maxLength={128} value={passwords.next} onChange={(e) => setPasswords((p) => ({ ...p, next: e.target.value }))} required /></Field>
            <Field id="pw-confirm" label="Confirm new password"><input id="pw-confirm" type="password" autoComplete="new-password" value={passwords.confirm} onChange={(e) => setPasswords((p) => ({ ...p, confirm: e.target.value }))} required /></Field>
          </div>
          <Status {...pwState} />
          <button type="submit" className="workspace-tool-action" disabled={pwState.busy}><KeyRound size={15} /> Change password</button>
        </form>
      </ToolCard>

      <ToolCard title="Active sessions" description="Devices currently signed in to your account.">
        {sessions === null ? <p role="status">Loading sessions…</p> : (
          <ul className="scenario-list">
            {sessions.map((s) => (
              <li key={s.id}>
                <div>
                  <strong><MonitorSmartphone size={14} /> {describeAgent(s.user_agent)}{s.current ? ' · this device' : ''}</strong>
                  <span>Signed in {s.created_at ? formatDateTime(s.created_at, dateFormat) : 'before session details were recorded'} · last active {s.last_seen_at ? formatDateTime(s.last_seen_at, dateFormat) : 'unknown'} · expires {formatDate(s.expires_at, dateFormat)}</span>
                </div>
                {!s.current && (
                  <div className="workspace-report-actions">
                    <button type="button" disabled={sessionState.busy} onClick={() => runSession(async () => { await accountApi.revokeSession(s.id); await loadSessions() }, 'Session signed out.')}>Sign out</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
        <div className="scenario-save-row" style={{ marginTop: 12 }}>
          {sessions?.length > 1 && (
            <button type="button" className="workspace-secondary-button" disabled={sessionState.busy}
              onClick={() => runSession(async () => { await accountApi.revokeOtherSessions(); await loadSessions() }, 'All other sessions signed out.')}>Sign out other devices</button>
          )}
          <button type="button" className="workspace-secondary-button" onClick={async () => { await logout(); navigate('/login', { replace: true }) }}><LogOut size={15} /> Sign out</button>
        </div>
        <Status {...sessionState} />
      </ToolCard>

      <ToolCard title="Delete account">
        <div className="settings-danger">
          <p>Permanently deletes your account, all saved data and every session. Export your data first if you need it. This cannot be undone.</p>
          <label htmlFor="delete-password">Enter your password to confirm</label>
          <div className="scenario-save-row">
            <input id="delete-password" type="password" autoComplete="current-password" value={deletePassword} onChange={(e) => setDeletePassword(e.target.value)} />
            <button type="button" className="settings-danger-button" disabled={!deletePassword || deleteState.busy}
              onClick={() => {
                if (!window.confirm('Delete your account and all data permanently?')) return
                runDelete(async () => {
                  await accountApi.deleteAccount(deletePassword)
                  clearLocal()
                  navigate('/', { replace: true })
                })
              }}>
              <Trash2 size={15} /> Delete my account
            </button>
          </div>
          <Status {...deleteState} />
        </div>
      </ToolCard>
    </>
  )
}

function NotificationsSection() {
  return (
    <ToolCard title="Notifications" description="Not available yet.">
      <div className="settings-privacy">
        <p>Startup Valuation sends only essential account emails (such as password resets) and no reminders or push notifications yet, so there is nothing to switch on or off here. Deadlines and overdue tasks are shown on your Overview and in the Progress tracker instead.</p>
        <p>When reminders are added, this section will let you choose them. Nothing will be sent before you opt in.</p>
      </div>
    </ToolCard>
  )
}

function PlanSection({ dateFormat }) {
  const { updateUser } = useAuth()
  const [summary, setSummary] = useState(null)
  const [error, setError] = useState('')
  const [proofError, setProofError] = useState('')

  useEffect(() => {
    let active = true
    paymentsApi.mine()
      .then(({ data }) => {
        if (!active) return
        setSummary(data)
        updateUser({ current_plan: data.current_plan, plan_expires_at: data.plan_expires_at })
      })
      .catch((err) => { if (active) setError(err.message || 'Could not load subscription status.') })
    return () => { active = false }
  }, [updateUser])

  async function openMyProof(item) {
    setProofError('')
    try {
      const res = await paymentsApi.proofBlob(item.id)
      saveBlob(res.data, item.proof_filename || `proof-${item.id}`)
    } catch (err) {
      setProofError(err.message || 'Could not download payment proof.')
    }
  }

  const pendingPayment = summary?.payments?.find((p) => p.status === 'pending')
  const latestRejected = summary?.payments?.find((p) => p.status === 'rejected')

  return (
    <>
      <ToolCard title="Plan and billing" description="Manage your subscription plan, renewal dates, and manual payment status.">
        <ToolError>{error}</ToolError>
        {!summary && !error && <p role="status">Loading plan details…</p>}
        {summary && (
          <>
            <div className="settings-plan">
              <div>
                <span>Current plan</span>
                <strong>{planDisplayName(summary.current_plan)}</strong>
                <small>
                  {summary.active_subscription
                    ? `Active from ${formatDate(summary.active_subscription.starts_at, dateFormat)} until ${formatDate(summary.active_subscription.expires_at, dateFormat)}.`
                    : 'Every working tool is included during preview. No payment method is stored.'}
                </small>
              </div>
              <div>
                <span>{summary.scheduled_subscription ? 'Scheduled next plan' : 'Upgrade options'}</span>
                {summary.scheduled_subscription ? (
                  <>
                    <strong>{planDisplayName(summary.scheduled_subscription.plan)} ({summary.scheduled_subscription.billing_cycle})</strong>
                    <small>
                      Starts {formatDate(summary.scheduled_subscription.starts_at, dateFormat)} through {formatDate(summary.scheduled_subscription.expires_at, dateFormat)}.
                    </small>
                  </>
                ) : (
                  <>
                    <strong>{summary.purchases_enabled ? 'Pro & Advisor available' : 'Coming soon'}</strong>
                    <small>
                      {summary.purchases_enabled
                        ? 'Pay via UPI or bank transfer. Plans activate after manual admin approval.'
                        : 'Manual checkout opens once the administrator configures payment details.'}
                    </small>
                  </>
                )}
              </div>
            </div>

            {pendingPayment && (
              <ToolNotice tone="warning">
                <strong>Pending Approval:</strong> Payment #{pendingPayment.id} for {planDisplayName(pendingPayment.plan)} ({pendingPayment.billing_cycle}) —{' '}
                {formatInr(pendingPayment.amount_inr)}, UTR {pendingPayment.utr} — is awaiting administrator verification. Your plan is not active yet.
              </ToolNotice>
            )}

            {!pendingPayment && latestRejected && summary.current_plan === 'free' && (
              <ToolNotice tone="warning">
                <strong>Last payment rejected:</strong> {latestRejected.rejection_reason}{' '}
                {summary.purchases_enabled && (
                  <Link to={`/app/checkout?plan=${latestRejected.plan}&billing=${latestRejected.billing_cycle}`}>
                    Submit a corrected payment
                  </Link>
                )}
              </ToolNotice>
            )}

            <div className="scenario-save-row" style={{ marginTop: 14 }}>
              {summary.purchases_enabled ? (
                <>
                  <Link to="/app/checkout?plan=pro&billing=monthly" className="workspace-tool-action">Purchase Pro</Link>
                  <Link to="/app/checkout?plan=advisor&billing=monthly" className="workspace-secondary-button">Purchase Advisor</Link>
                </>
              ) : (
                <Link to="/#pricing" className="workspace-secondary-button">See planned plans</Link>
              )}
            </div>
          </>
        )}
      </ToolCard>

      {summary && summary.payments.length > 0 && (
        <ToolCard title="Payment history" description="All manual payment requests submitted from your account.">
          <ToolError>{proofError}</ToolError>
          <div className="pay-admin-list">
            {summary.payments.map((item) => (
              <article key={item.id} className="pay-history-row">
                <div>
                  <span className={`pay-status-badge pay-status-badge--${item.status}`}>{statusLabel(item.status)}</span>
                  <strong>{planDisplayName(item.plan)} ({item.billing_cycle}) · {formatInr(item.amount_inr)}</strong>
                  <small>UTR: {item.utr} · Paid {formatDate(item.payment_date, dateFormat)} · Submitted {formatDateTime(item.created_at, dateFormat)}</small>
                  {item.rejection_reason && <p className="pay-admin-reason"><strong>Reason:</strong> {item.rejection_reason}</p>}
                </div>
                <div className="scenario-save-row">
                  {item.proof_filename && (
                    <button type="button" className="workspace-secondary-button" onClick={() => openMyProof(item)}>
                      <Download size={14} /> Proof
                    </button>
                  )}
                  {item.status === 'rejected' && summary.purchases_enabled && (
                    <Link to={`/app/checkout?plan=${item.plan}&billing=${item.billing_cycle}`} className="workspace-secondary-button">
                      Resubmit
                    </Link>
                  )}
                </div>
              </article>
            ))}
          </div>
        </ToolCard>
      )}
    </>
  )
}

function PrivacySection() {
  return (
    <ToolCard title="Privacy and data retention">
      <div className="settings-privacy">
        <p><strong>What is stored:</strong> your email, a salted Argon2 hash of your password (never the password itself), optional name and photo, preferences, and the valuations, scenarios, roadmaps and progress you choose to save.</p>
        <p><strong>Who can see it:</strong> only you. Every private request is checked against your account on the server; other users cannot read or change your records.</p>
        <p><strong>Retention:</strong> data is kept until you delete it. Sessions expire automatically after their lifetime (shown above) or when you sign out. Deleting your account removes your records from the live database; backups kept by the hosting provider follow its own retention schedule.</p>
        <p><strong>Your controls:</strong> export everything, delete your workspace, or delete your account from the Workspace and Security sections.</p>
        <p><Link to="/privacy">Read the privacy notice</Link> · <Link to="/terms">Terms</Link></p>
      </div>
    </ToolCard>
  )
}

export default function Settings() {
  const [searchParams] = useSearchParams()
  const requestedSection = searchParams.get('section')
  const validSection = SECTIONS.some(([id]) => id === requestedSection) ? requestedSection : 'account'
  const [account, setAccount] = useState(null)
  const [settings, setSettings] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [section, setSection] = useState(validSection)
  const [saveState, runSave, setSaveState] = useAction()

  useEffect(() => {
    accountApi.get()
      .then(({ data }) => { setAccount(data); setSettings(fromServerPreferences(data.preferences)) })
      .catch((e) => setLoadError(e.message || 'Your settings could not be loaded.'))
  }, [])

  const save = () => {
    const normalized = {
      ...settings,
      preferences: {
        ...settings.preferences,
        defaultAssumptions: Object.fromEntries(Object.entries(settings.preferences.defaultAssumptions).map(([k, v]) => [k, v === '' ? '' : Number(v)])),
      },
    }
    const problem = validateSettings(normalized)
    if (problem) return setSaveState({ busy: false, error: problem, message: '' })
    return runSave(async () => {
      const { data } = await accountApi.updatePreferences(toServerPreferences(normalized))
      const fresh = fromServerPreferences(data.preferences)
      setAccount(data)
      setSettings(fresh)
      saveSettings(fresh)
      applyTheme(fresh.appearance.theme)
    }, 'Saved to your account.')
  }

  const dateFormat = settings?.preferences.dateFormat
  return (
    <ToolPage eyebrow="ACCOUNT" title="Settings" description="Manage your profile, preferences, workspace data and account security.">
      <ToolError>{loadError}</ToolError>
      {!account || !settings ? (!loadError && <p role="status">Loading settings…</p>) : (
        <>
          <nav className="segmented settings-tabs" aria-label="Settings sections">
            {SECTIONS.map(([id, label]) => (
              <button key={id} type="button" aria-pressed={section === id} onClick={() => { setSection(id); setSaveState({ busy: false, error: '', message: '' }) }}>{label}</button>
            ))}
          </nav>
          {section === 'account' && <AccountSection account={account} setAccount={setAccount} dateFormat={dateFormat} />}
          {section === 'preferences' && <PreferencesSection settings={settings} setSettings={setSettings} onSave={save} state={saveState} />}
          {section === 'workspace' && <WorkspaceSection settings={settings} setSettings={setSettings} onSave={save} state={saveState} insights={account?.preferences?.insights} />}
          {section === 'security' && <SecuritySection dateFormat={dateFormat} />}
          {section === 'notifications' && <NotificationsSection />}
          {section === 'plan' && <PlanSection dateFormat={dateFormat} />}
          {section === 'privacy' && <PrivacySection />}
        </>
      )}
    </ToolPage>
  )
}
