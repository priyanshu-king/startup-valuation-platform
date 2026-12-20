import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, Eye, Trash2, Upload, X, XCircle } from 'lucide-react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '@/contexts/AuthContext'
import { adminPaymentsApi, paymentsApi, saveBlob } from '@/services/api'
import { formatInr } from '@/services/currency'
import {
  ALLOWED_QR_EXTENSIONS,
  ALLOWED_QR_TYPES,
  formatBytes,
  isPlaceholderValue,
  MAX_QR_BYTES,
  planDisplayName,
  statusLabel,
  validatePaymentSettingsForm,
  validateUploadFile,
} from '@/services/payments'
import { formatDate, formatDateTime } from '@/services/userSettings'
import { ToolCard, ToolError, ToolNotice, ToolPage } from './ToolUi'

const STATUS_FILTERS = [['pending', 'Pending'], ['approved', 'Approved'], ['rejected', 'Rejected'], ['all', 'All']]

function ProofModal({ proof, onClose }) {
  if (!proof) return null
  const isPdf = proof.contentType === 'application/pdf'
  return (
    <div className="pay-modal-backdrop" role="dialog" aria-modal="true" aria-label="Payment proof preview">
      <div className="pay-modal">
        <div className="pay-modal__head">
          <div>
            <h3>Payment proof</h3>
            <p>{proof.filename}</p>
          </div>
          <div className="scenario-save-row">
            <button type="button" className="workspace-secondary-button" onClick={() => saveBlob(proof.blob, proof.filename)}>
              Download
            </button>
            <button type="button" className="workspace-secondary-button" onClick={onClose} aria-label="Close preview">
              <X size={15} /> Close
            </button>
          </div>
        </div>
        <div className="pay-modal__body">
          {isPdf ? (
            <div className="pay-pdf-box">
              <p>PDF proofs open safely via download so browser plugin policies never block inspection.</p>
              <button type="button" className="workspace-tool-action" onClick={() => saveBlob(proof.blob, proof.filename)}>
                Download PDF proof
              </button>
            </div>
          ) : (
            <img src={proof.url} alt={`Payment proof ${proof.filename}`} className="pay-modal__image" />
          )}
        </div>
      </div>
    </div>
  )
}

function PaymentRowCard({ item, onUpdated, onViewProof }) {
  const [note, setNote] = useState(item.admin_note || '')
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => { setNote(item.admin_note || '') }, [item.admin_note])

  async function saveNote() {
    setBusy(true); setError(''); setMessage('')
    try {
      const { data } = await adminPaymentsApi.updateNote(item.id, note)
      onUpdated(data)
      setMessage('Internal note saved.')
    } catch (err) {
      setError(err.message || 'Could not save note.')
    } finally {
      setBusy(false)
    }
  }

  async function approve() {
    if (!window.confirm(`Approve payment #${item.id} (${formatInr(item.amount_inr)}, UTR: ${item.utr}) for ${item.user_email}?`)) return
    setBusy(true); setError(''); setMessage('')
    try {
      const { data } = await adminPaymentsApi.approve(item.id, note)
      onUpdated(data.payment)
      setMessage(`Approved. Subscription status: ${statusLabel(data.subscription?.status || 'active')}.`)
    } catch (err) {
      setError(err.message || 'Approval failed.')
    } finally {
      setBusy(false)
    }
  }

  async function reject() {
    if (reason.trim().length < 5) {
      setError('Enter a clear rejection reason (at least 5 characters).')
      return
    }
    setBusy(true); setError(''); setMessage('')
    try {
      const { data } = await adminPaymentsApi.reject(item.id, reason.trim(), note)
      onUpdated(data.payment)
      setRejecting(false)
      setReason('')
      setMessage('Payment rejected. Customer has been notified.')
    } catch (err) {
      setError(err.message || 'Rejection failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="pay-admin-item">
      <div className="pay-admin-item__top">
        <div>
          <span className={`pay-status-badge pay-status-badge--${item.status}`}>{statusLabel(item.status)}</span>
          <strong>{item.user_name || 'No name provided'} · {item.user_email}</strong>
          <small>
            Payment #{item.id} · Submitted {formatDateTime(item.created_at, 'DD MMM YYYY')}
          </small>
        </div>
        <div className="pay-admin-item__amount">
          <strong>{formatInr(item.amount_inr)}</strong>
          <span>{planDisplayName(item.plan)} · {item.billing_cycle}</span>
        </div>
      </div>

      <dl className="pay-admin-meta">
        <div><dt>UTR / Reference</dt><dd>{item.utr}</dd></div>
        <div><dt>Payment Date</dt><dd>{formatDate(item.payment_date, 'DD MMM YYYY')}</dd></div>
        <div>
          <dt>Proof</dt>
          <dd>
            {item.proof_filename ? (
              <button type="button" className="workspace-link-button" onClick={() => onViewProof(item)}>
                <Eye size={13} /> {item.proof_filename} ({formatBytes(item.proof_size_bytes)})
              </button>
            ) : 'Missing'}
          </dd>
        </div>
        <div>
          <dt>Reviewed By</dt>
          <dd>
            {item.reviewed_by_email
              ? `${item.reviewed_by_name || item.reviewed_by_email} (${formatDateTime(item.reviewed_at, 'DD MMM YYYY')})`
              : 'Not reviewed yet'}
          </dd>
        </div>
      </dl>

      {item.rejection_reason && (
        <p className="pay-admin-reason"><strong>Rejection reason:</strong> {item.rejection_reason}</p>
      )}

      <div className="workspace-tool-field">
        <label htmlFor={`note-${item.id}`}>Internal admin note (never shown to customer)</label>
        <div className="scenario-save-row">
          <input
            id={`note-${item.id}`}
            type="text"
            maxLength={1000}
            value={note}
            placeholder="Add verification notes…"
            onChange={(event) => setNote(event.target.value)}
            disabled={busy}
          />
          <button type="button" className="workspace-secondary-button" onClick={saveNote} disabled={busy}>
            Save note
          </button>
        </div>
      </div>

      {item.status === 'pending' && !rejecting && (
        <div className="scenario-save-row" style={{ marginTop: 12 }}>
          <button type="button" className="workspace-tool-action" onClick={approve} disabled={busy}>
            <CheckCircle2 size={15} /> Approve payment
          </button>
          <button type="button" className="settings-danger-button" onClick={() => setRejecting(true)} disabled={busy}>
            <XCircle size={15} /> Reject payment
          </button>
        </div>
      )}

      {item.status === 'pending' && rejecting && (
        <div className="pay-reject-box">
          <label htmlFor={`reject-${item.id}`}>Rejection reason (visible to customer) *</label>
          <textarea
            id={`reject-${item.id}`}
            rows={2}
            maxLength={1000}
            placeholder="Explain why the payment could not be verified (e.g., UTR not found or blurry screenshot)."
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            disabled={busy}
          />
          <div className="scenario-save-row" style={{ marginTop: 10 }}>
            <button type="button" className="settings-danger-button" onClick={reject} disabled={busy}>
              Confirm rejection
            </button>
            <button type="button" className="workspace-secondary-button" onClick={() => { setRejecting(false); setReason('') }} disabled={busy}>
              Cancel
            </button>
          </div>
        </div>
      )}

      <ToolError>{error}</ToolError>
      {message && <p className="scenario-message" role="status">{message}</p>}
    </article>
  )
}

function PaymentsQueueTab() {
  const [filter, setFilter] = useState('pending')
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')
  const [proof, setProof] = useState(null)

  const load = useCallback(async (status) => {
    setError('')
    try {
      const { data } = await adminPaymentsApi.list(status)
      setItems(data)
    } catch (err) {
      setError(err.message || 'Could not load payment requests.')
    }
  }, [])

  useEffect(() => { load(filter) }, [filter, load])

  useEffect(() => () => { if (proof?.url) URL.revokeObjectURL(proof.url) }, [proof])

  async function openProof(item) {
    setError('')
    try {
      const res = await adminPaymentsApi.proofBlob(item.id)
      const blob = res.data
      const url = URL.createObjectURL(blob)
      if (proof?.url) URL.revokeObjectURL(proof.url)
      setProof({ url, blob, filename: item.proof_filename || `proof-${item.id}`, contentType: item.proof_content_type || blob.type })
    } catch (err) {
      setError(err.message || 'Could not load payment proof.')
    }
  }

  function handleUpdated(updated) {
    if (filter !== 'all' && updated.status !== filter) {
      setItems((prev) => (prev ? prev.filter((row) => row.id !== updated.id) : []))
    } else {
      setItems((prev) => (prev ? prev.map((row) => (row.id === updated.id ? updated : row)) : [updated]))
    }
  }

  return (
    <ToolCard title="Payment requests & history" description="Review uploaded proofs, verify UTRs against your bank statement, and approve or reject requests.">
      <div className="segmented" role="group" aria-label="Filter payments" style={{ marginBottom: 16 }}>
        {STATUS_FILTERS.map(([key, label]) => (
          <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>
        ))}
      </div>
      <ToolError>{error}</ToolError>
      {items === null && !error && <p role="status">Loading payments…</p>}
      {items && items.length === 0 && <p className="scenario-empty">No {filter === 'all' ? '' : filter} payment requests found.</p>}
      <div className="pay-admin-list">
        {items?.map((item) => (
          <PaymentRowCard key={item.id} item={item} onUpdated={handleUpdated} onViewProof={openProof} />
        ))}
      </div>
      <ProofModal proof={proof} onClose={() => { if (proof?.url) URL.revokeObjectURL(proof.url); setProof(null) }} />
    </ToolCard>
  )
}

function PaymentSettingsTab() {
  const [form, setForm] = useState(null)
  const [qrUrl, setQrUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})
  const [message, setMessage] = useState('')

  const loadQr = useCallback(async (hasQr) => {
    setQrUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return ''
    })
    if (!hasQr) return
    try {
      const qrRes = await paymentsApi.qrBlob()
      setQrUrl(URL.createObjectURL(qrRes.data))
    } catch {
      // QR preview is optional.
    }
  }, [])

  useEffect(() => {
    let active = true
    adminPaymentsApi.getSettings()
      .then(({ data }) => {
        if (!active) return
        setForm(data)
        if (data.has_qr) loadQr(true)
      })
      .catch((err) => { if (active) setError(err.message || 'Could not load payment settings.') })
    return () => { active = false }
  }, [loadQr])

  useEffect(() => () => { if (qrUrl) URL.revokeObjectURL(qrUrl) }, [qrUrl])

  const setField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }))
    setFieldErrors((prev) => ({ ...prev, [key]: '' }))
  }

  async function save(event) {
    event.preventDefault()
    setError(''); setMessage('')
    const validation = validatePaymentSettingsForm(form)
    if (Object.keys(validation).length > 0) {
      setFieldErrors(validation)
      setError('Fix the highlighted fields before saving.')
      return
    }
    setBusy(true)
    try {
      const payload = {
        upi_id: form.upi_id.trim(),
        account_holder_name: form.account_holder_name.trim(),
        bank_name: form.bank_name.trim(),
        account_number: form.account_number.trim(),
        ifsc_code: form.ifsc_code.trim().toUpperCase(),
        pro_monthly_inr: Number(form.pro_monthly_inr),
        pro_annual_inr: Number(form.pro_annual_inr),
        advisor_monthly_inr: Number(form.advisor_monthly_inr),
        advisor_annual_inr: Number(form.advisor_annual_inr),
        purchases_enabled: Boolean(form.purchases_enabled),
      }
      const { data } = await adminPaymentsApi.updateSettings(payload)
      setForm(data)
      setMessage('Payment settings saved.')
    } catch (err) {
      setError(err.message || 'Could not save payment settings.')
    } finally {
      setBusy(false)
    }
  }

  async function uploadQr(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    const issue = validateUploadFile(file, {
      allowedTypes: ALLOWED_QR_TYPES,
      allowedExtensions: ALLOWED_QR_EXTENSIONS,
      maxBytes: MAX_QR_BYTES,
      label: 'UPI QR image',
    })
    if (issue) { setError(issue); return }
    setBusy(true); setError(''); setMessage('')
    try {
      const fd = new FormData()
      fd.append('qr', file)
      const { data } = await adminPaymentsApi.uploadQr(fd)
      setForm((prev) => ({ ...prev, has_qr: data.has_qr, updated_at: data.updated_at, updated_by_id: data.updated_by_id }))
      await loadQr(true)
      setMessage('UPI QR image uploaded.')
    } catch (err) {
      setError(err.message || 'Could not upload QR image.')
    } finally {
      setBusy(false)
    }
  }

  async function removeQr() {
    setBusy(true); setError(''); setMessage('')
    try {
      const { data } = await adminPaymentsApi.deleteQr()
      setForm((prev) => ({ ...prev, has_qr: data.has_qr, updated_at: data.updated_at, updated_by_id: data.updated_by_id }))
      await loadQr(false)
      setMessage('UPI QR image removed.')
    } catch (err) {
      setError(err.message || 'Could not remove QR image.')
    } finally {
      setBusy(false)
    }
  }

  if (!form) {
    return (
      <ToolCard title="Payment configuration">
        <ToolError>{error}</ToolError>
        {!error && <p role="status">Loading payment configuration…</p>}
      </ToolCard>
    )
  }

  const hasPlaceholder = [
    form.upi_id, form.account_holder_name, form.bank_name, form.account_number, form.ifsc_code,
  ].some(isPlaceholderValue)

  return (
    <ToolCard
      title="Payment configuration"
      description="Configure your UPI ID, QR code, bank transfer details, and INR prices. Purchases stay disabled until all placeholder values are replaced."
    >
      {!form.is_configured && (
        <ToolNotice tone="warning">
          Payment details currently use placeholders. Replace every field with real banking/UPI details before enabling purchases.
        </ToolNotice>
      )}
      <form onSubmit={save}>
        <div className="workspace-tool-grid workspace-tool-grid--two">
          <div className="workspace-tool-field">
            <label htmlFor="cfg-upi">UPI ID *</label>
            <input id="cfg-upi" value={form.upi_id} maxLength={120} onChange={(e) => setField('upi_id', e.target.value)} />
            {fieldErrors.upi_id && <p className="workspace-tool-field__error">{fieldErrors.upi_id}</p>}
          </div>
          <div className="workspace-tool-field">
            <label htmlFor="cfg-holder">Bank account holder name *</label>
            <input id="cfg-holder" value={form.account_holder_name} maxLength={120} onChange={(e) => setField('account_holder_name', e.target.value)} />
            {fieldErrors.account_holder_name && <p className="workspace-tool-field__error">{fieldErrors.account_holder_name}</p>}
          </div>
          <div className="workspace-tool-field">
            <label htmlFor="cfg-bank">Bank name *</label>
            <input id="cfg-bank" value={form.bank_name} maxLength={120} onChange={(e) => setField('bank_name', e.target.value)} />
            {fieldErrors.bank_name && <p className="workspace-tool-field__error">{fieldErrors.bank_name}</p>}
          </div>
          <div className="workspace-tool-field">
            <label htmlFor="cfg-acc">Account number *</label>
            <input id="cfg-acc" value={form.account_number} maxLength={64} onChange={(e) => setField('account_number', e.target.value)} />
            {fieldErrors.account_number && <p className="workspace-tool-field__error">{fieldErrors.account_number}</p>}
          </div>
          <div className="workspace-tool-field">
            <label htmlFor="cfg-ifsc">IFSC code *</label>
            <input id="cfg-ifsc" value={form.ifsc_code} maxLength={32} onChange={(e) => setField('ifsc_code', e.target.value.toUpperCase())} />
            {fieldErrors.ifsc_code && <p className="workspace-tool-field__error">{fieldErrors.ifsc_code}</p>}
          </div>
        </div>

        <h3 className="pay-section-subhead">Plan pricing (INR)</h3>
        <div className="workspace-tool-grid workspace-tool-grid--two">
          {[
            ['pro_monthly_inr', 'Pro monthly (₹)'],
            ['pro_annual_inr', 'Pro annual (₹)'],
            ['advisor_monthly_inr', 'Advisor monthly (₹)'],
            ['advisor_annual_inr', 'Advisor annual (₹)'],
          ].map(([key, label]) => (
            <div key={key} className="workspace-tool-field">
              <label htmlFor={`cfg-${key}`}>{label}</label>
              <input id={`cfg-${key}`} type="number" min={1} max={1000000} step={1} value={form[key]} onChange={(e) => setField(key, e.target.value)} />
              {fieldErrors[key] && <p className="workspace-tool-field__error">{fieldErrors[key]}</p>}
            </div>
          ))}
        </div>

        <label className="pay-toggle-row">
          <input
            type="checkbox"
            checked={Boolean(form.purchases_enabled)}
            disabled={hasPlaceholder && !form.purchases_enabled}
            onChange={(e) => setField('purchases_enabled', e.target.checked)}
          />
          <span>Enable manual purchases on the Pricing page and Checkout</span>
        </label>

        <ToolError>{error}</ToolError>
        {message && <p className="scenario-message" role="status">{message}</p>}

        <button type="submit" className="workspace-tool-action" disabled={busy}>
          {busy ? 'Saving…' : 'Save payment settings'}
        </button>
      </form>

      <div className="pay-qr-admin">
        <h3 className="pay-section-subhead">UPI QR Code Image</h3>
        <p className="scenario-empty">PNG, JPEG, or WebP, up to 1 MB. Stored privately and streamed only to signed-in users on Checkout.</p>
        {qrUrl && <img src={qrUrl} alt="Current UPI QR code" className="pay-qr-image" style={{ marginTop: 10 }} />}
        <div className="scenario-save-row" style={{ marginTop: 12 }}>
          <label className="workspace-secondary-button pay-file-btn">
            <Upload size={14} /> {form.has_qr ? 'Replace QR image' : 'Upload QR image'}
            <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" onChange={uploadQr} disabled={busy} />
          </label>
          {form.has_qr && (
            <button type="button" className="workspace-secondary-button" onClick={removeQr} disabled={busy}>
              <Trash2 size={14} /> Remove QR
            </button>
          )}
        </div>
      </div>
    </ToolCard>
  )
}

export default function AdminPayments() {
  const { user, loading } = useAuth()
  const [tab, setTab] = useState('queue')

  if (loading) return <p role="status">Checking administrator access…</p>
  if (!user?.is_admin) return <Navigate to="/app/overview" replace />

  return (
    <ToolPage
      eyebrow="ADMINISTRATION"
      title="Manual Payments"
      description="Verify incoming UPI/bank transfers, approve or reject subscriptions, and manage payment instructions."
    >
      <nav className="segmented settings-tabs" aria-label="Admin payment sections">
        <button type="button" aria-pressed={tab === 'queue'} onClick={() => setTab('queue')}>Payments Queue</button>
        <button type="button" aria-pressed={tab === 'settings'} onClick={() => setTab('settings')}>Payment Settings</button>
      </nav>
      {tab === 'queue' ? <PaymentsQueueTab /> : <PaymentSettingsTab />}
    </ToolPage>
  )
}
