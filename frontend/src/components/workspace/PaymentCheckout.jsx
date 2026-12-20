import { useEffect, useState } from 'react'
import { Check, CheckCircle2, Clock3, Copy, Upload } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { localToday, paymentsApi } from '@/services/api'
import { formatInr } from '@/services/currency'
import {
  ALLOWED_PROOF_EXTENSIONS,
  ALLOWED_PROOF_TYPES,
  formatBytes,
  MAX_PROOF_BYTES,
  normalizeUtrInput,
  planDisplayName,
  validateUploadFile,
  validateUtr,
} from '@/services/payments'
import { ToolCard, ToolError, ToolNotice, ToolPage } from './ToolUi'

function CopyRow({ label, value }) {
  const [copied, setCopied] = useState(false)

  async function copyValue() {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="pay-detail-row">
      <div className="pay-detail-row__text">
        <span>{label}</span>
        <strong>{value}</strong>
      </div>
      <button type="button" className="workspace-secondary-button pay-copy-btn" onClick={copyValue} aria-label={`Copy ${label}`}>
        {copied ? <><Check size={14} /> Copied</> : <><Copy size={14} /> Copy</>}
      </button>
    </div>
  )
}

export default function PaymentCheckout() {
  const [params, setParams] = useSearchParams()
  const initialPlan = params.get('plan') === 'advisor' ? 'advisor' : 'pro'
  const initialBilling = params.get('billing') === 'annual' ? 'annual' : 'monthly'

  const [plan, setPlan] = useState(initialPlan)
  const [billing, setBilling] = useState(initialBilling)
  const [instructions, setInstructions] = useState(null)
  const [qrUrl, setQrUrl] = useState('')
  const [loadError, setLoadError] = useState('')

  const [utr, setUtr] = useState('')
  const [paymentDate, setPaymentDate] = useState(localToday())
  const [proofFile, setProofFile] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState('')
  const [submitted, setSubmitted] = useState(null)

  useEffect(() => {
    let active = true
    let objectUrl = ''
    paymentsApi.instructions()
      .then(async ({ data }) => {
        if (!active) return
        setInstructions(data)
        if (data.has_qr) {
          try {
            const qrRes = await paymentsApi.qrBlob()
            if (!active) return
            objectUrl = URL.createObjectURL(qrRes.data)
            setQrUrl(objectUrl)
          } catch {
            // QR is optional when bank transfer details are configured.
          }
        }
      })
      .catch((error) => {
        if (active) setLoadError(error.message || 'Could not load payment instructions.')
      })
    return () => {
      active = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [])

  function selectPlan(nextPlan) {
    setPlan(nextPlan)
    setParams({ plan: nextPlan, billing }, { replace: true })
  }

  function selectBilling(nextBilling) {
    setBilling(nextBilling)
    setParams({ plan, billing: nextBilling }, { replace: true })
  }

  const selectedPlan = instructions?.plans?.find((item) => item.plan === plan)
  const amountInr = selectedPlan ? (billing === 'annual' ? selectedPlan.annual_inr : selectedPlan.monthly_inr) : null
  const enabled = Boolean(instructions?.is_configured && instructions?.purchases_enabled)

  function onFileChange(event) {
    const file = event.target.files?.[0] || null
    setFormError('')
    if (!file) {
      setProofFile(null)
      return
    }
    const issue = validateUploadFile(file, {
      allowedTypes: ALLOWED_PROOF_TYPES,
      allowedExtensions: ALLOWED_PROOF_EXTENSIONS,
      maxBytes: MAX_PROOF_BYTES,
      label: 'payment proof',
    })
    if (issue) {
      setFormError(issue)
      event.target.value = ''
      setProofFile(null)
      return
    }
    setProofFile(file)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setFormError('')
    if (!enabled) {
      setFormError('Manual purchases are not enabled yet.')
      return
    }
    const utrError = validateUtr(utr)
    if (utrError) {
      setFormError(utrError)
      return
    }
    if (!paymentDate) {
      setFormError('Select the date you made the payment.')
      return
    }
    const fileError = validateUploadFile(proofFile, {
      allowedTypes: ALLOWED_PROOF_TYPES,
      allowedExtensions: ALLOWED_PROOF_EXTENSIONS,
      maxBytes: MAX_PROOF_BYTES,
      label: 'payment proof',
    })
    if (fileError) {
      setFormError(fileError)
      return
    }

    setSubmitting(true)
    try {
      const formData = new FormData()
      formData.append('plan', plan)
      formData.append('billing_cycle', billing)
      formData.append('utr', normalizeUtrInput(utr))
      formData.append('payment_date', paymentDate)
      if (amountInr != null) formData.append('expected_amount_inr', String(amountInr))
      formData.append('proof', proofFile)

      const { data } = await paymentsApi.submit(formData)
      setSubmitted(data)
      setUtr('')
      setProofFile(null)
    } catch (error) {
      setFormError(error.message || 'Could not submit your payment request. Please check your details and try again.')
    } finally {
      setSubmitting(false)
    }
  }

  if (submitted) {
    return (
      <ToolPage
        eyebrow="BILLING & SUBSCRIPTION"
        title="Payment submitted"
        description="Your payment proof is securely stored and waiting for administrator verification."
      >
        <ToolCard>
          <div className="pay-confirm">
            <CheckCircle2 size={28} aria-hidden="true" />
            <div>
              <h2>Pending Approval</h2>
              <p>
                We received your payment request for <strong>{planDisplayName(submitted.plan)} ({submitted.billing_cycle})</strong> —{' '}
                <strong>{formatInr(submitted.amount_inr)}</strong> (UTR: <strong>{submitted.utr}</strong>).
              </p>
              <p>
                Your subscription is <strong>not active yet</strong>. It will be activated only after an administrator verifies the transfer.
              </p>
            </div>
          </div>
          <div className="scenario-save-row" style={{ marginTop: 18 }}>
            <Link to="/app/settings?section=plan" className="workspace-tool-action">View Plan &amp; Payment Status</Link>
            <Link to="/app/overview" className="workspace-secondary-button">Back to Overview</Link>
          </div>
        </ToolCard>
      </ToolPage>
    )
  }

  return (
    <ToolPage
      eyebrow="MANUAL PAYMENT"
      title={`Purchase ${planDisplayName(plan)}`}
      description="Complete the UPI or bank transfer below, then submit your UTR and payment proof for manual admin approval."
    >
      <ToolError>{loadError}</ToolError>
      {!instructions && !loadError && <p role="status">Loading payment details…</p>}
      {instructions && (
        <>
          <ToolCard title="1. Selected plan & payable amount" description="Prices are verified on the server when your payment request is submitted.">
            <div className="pay-plan-controls">
              <div className="segmented" role="group" aria-label="Plan">
                <button type="button" aria-pressed={plan === 'pro'} onClick={() => selectPlan('pro')}>Pro</button>
                <button type="button" aria-pressed={plan === 'advisor'} onClick={() => selectPlan('advisor')}>Advisor</button>
              </div>
              <div className="segmented" role="group" aria-label="Billing cycle">
                <button type="button" aria-pressed={billing === 'monthly'} onClick={() => selectBilling('monthly')}>Monthly</button>
                <button type="button" aria-pressed={billing === 'annual'} onClick={() => selectBilling('annual')}>Annual</button>
              </div>
            </div>
            <div className="pay-amount-banner">
              <span>Payable amount ({planDisplayName(plan)} · {billing})</span>
              <strong>{amountInr != null ? formatInr(amountInr) : '—'}</strong>
            </div>
            {!enabled && (
              <ToolNotice tone="warning">
                Manual purchases are currently paused while the administrator configures payment details. You cannot submit a payment yet.
              </ToolNotice>
            )}
          </ToolCard>

          <ToolCard title="2. Transfer details" description="Use either the UPI QR / UPI ID or the bank transfer details below.">
            <div className="pay-instructions-grid">
              <div className="pay-qr-panel">
                <span>UPI QR Code</span>
                {qrUrl ? (
                  <img src={qrUrl} alt="Configured UPI payment QR code" className="pay-qr-image" />
                ) : (
                  <div className="pay-qr-placeholder">
                    <Clock3 size={22} aria-hidden="true" />
                    <p>{enabled ? 'No QR image uploaded. Use the UPI ID or bank details.' : 'UPI QR will appear here once configured by the admin.'}</p>
                  </div>
                )}
              </div>
              <div className="pay-details-list">
                <CopyRow label="UPI ID" value={instructions.upi_id} />
                <CopyRow label="Account Holder Name" value={instructions.account_holder_name} />
                <CopyRow label="Bank Name" value={instructions.bank_name} />
                <CopyRow label="Account Number" value={instructions.account_number} />
                <CopyRow label="IFSC Code" value={instructions.ifsc_code} />
              </div>
            </div>
          </ToolCard>

          <ToolCard
            title="3. Submit transaction reference & proof"
            description="Every payment is verified manually. Uploading a screenshot alone does not activate a subscription."
          >
            <form onSubmit={handleSubmit}>
              <div className="workspace-tool-grid workspace-tool-grid--two">
                <div className="workspace-tool-field">
                  <label htmlFor="pay-utr">Transaction reference / UTR *</label>
                  <input
                    id="pay-utr"
                    type="text"
                    required
                    maxLength={64}
                    placeholder="Enter 12-digit UTR or bank ref"
                    value={utr}
                    onChange={(event) => setUtr(event.target.value)}
                    disabled={!enabled || submitting}
                  />
                  <p>Duplicate UTRs are blocked across pending and approved requests.</p>
                </div>
                <div className="workspace-tool-field">
                  <label htmlFor="pay-date">Payment date *</label>
                  <input
                    id="pay-date"
                    type="date"
                    required
                    max={localToday()}
                    value={paymentDate}
                    onChange={(event) => setPaymentDate(event.target.value)}
                    disabled={!enabled || submitting}
                  />
                </div>
              </div>

              <div className="workspace-tool-field" style={{ marginTop: 14 }}>
                <label htmlFor="pay-proof">Payment proof (PNG, JPEG, WebP, or PDF · max 5 MB) *</label>
                <div className="pay-upload-row">
                  <input
                    id="pay-proof"
                    type="file"
                    accept="image/png,image/jpeg,image/webp,application/pdf"
                    onChange={onFileChange}
                    disabled={!enabled || submitting}
                  />
                  {proofFile && (
                    <span className="pay-file-meta">
                      <Upload size={14} aria-hidden="true" /> {proofFile.name} ({formatBytes(proofFile.size)})
                    </span>
                  )}
                </div>
                <p>Proofs are stored privately in the database and visible only to you and authorized administrators.</p>
              </div>

              <ToolError>{formError}</ToolError>

              <div className="scenario-save-row" style={{ marginTop: 18 }}>
                <button type="submit" className="workspace-tool-action" disabled={!enabled || submitting}>
                  {submitting ? 'Submitting…' : 'Submit payment for approval'}
                </button>
                <Link to="/app/settings?section=plan" className="workspace-secondary-button">Cancel</Link>
              </div>
            </form>
          </ToolCard>
        </>
      )}
    </ToolPage>
  )
}
