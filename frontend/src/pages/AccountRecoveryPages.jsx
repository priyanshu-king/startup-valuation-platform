/**
 * Account recovery pages (Phase 4A): forgot password, reset password and
 * confirm email. They reuse the sign-in card so they look like the rest of
 * the authentication screens.
 */
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { authApi } from '@/services/api'
import { clearTokenFromLocation, passwordProblem, tokenFromLocation } from '@/services/accountRecovery'

/** Read the link's token once, then remove it from the address bar. */
function useLinkToken() {
  const [token] = useState(() => tokenFromLocation())
  useEffect(() => { clearTokenFromLocation() }, [])
  return token
}

function AuthCard({ title, description, children }) {
  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <Link to="/" className="auth-brand">Startup <strong>Valuation</strong></Link>
        <p className="auth-eyebrow">ACCOUNT RECOVERY</p>
        <h1 id="auth-title">{title}</h1>
        {description && <p className="auth-description">{description}</p>}
        {children}
        <p className="auth-toggle"><Link to="/login">Back to sign in</Link></p>
      </section>
    </main>
  )
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const { data } = await authApi.requestPasswordReset(email.trim().toLowerCase())
      setNotice(data.message)
    } catch (requestError) {
      setError(requestError.message || 'Could not send the email. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthCard title="Reset your password" description="Enter the email address you sign in with. We will send a link that works once and expires in 30 minutes.">
      {notice && <p className="auth-notice" role="status">{notice}</p>}
      {error && <p className="auth-error" role="alert">{error}</p>}
      <form onSubmit={submit}>
        <label htmlFor="forgot-email">Email address</label>
        <input id="forgot-email" type="email" autoComplete="email" required maxLength={320} placeholder="name@company.com" value={email} onChange={(event) => setEmail(event.target.value)} />
        <button type="submit" disabled={busy}>{busy ? 'Please wait…' : notice ? 'Send again' : 'Send reset link'}</button>
      </form>
    </AuthCard>
  )
}

export function ResetPasswordPage() {
  const token = useLinkToken()
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    const problem = passwordProblem(password, confirmation)
    if (problem) { setError(problem); return }
    setBusy(true)
    setError('')
    try {
      const { data } = await authApi.confirmPasswordReset(token, password)
      setDone(data.message)
      setPassword('')
      setConfirmation('')
    } catch (requestError) {
      setError(requestError.message || 'Could not reset the password. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  if (!token) {
    return (
      <AuthCard title="Reset your password">
        <p className="auth-error" role="alert">This page needs the link from your reset email. Links work once and expire after 30 minutes.</p>
        <p className="auth-toggle"><Link to="/forgot-password">Request a new reset link</Link></p>
      </AuthCard>
    )
  }

  if (done) {
    return (
      <AuthCard title="Password changed">
        <p className="auth-notice" role="status">{done}</p>
      </AuthCard>
    )
  }

  return (
    <AuthCard title="Choose a new password" description="Use at least 12 characters. Every device signed in to your account will be signed out.">
      {error && <p className="auth-error" role="alert">{error}</p>}
      {error && /expired|invalid|used/i.test(error) && <p className="auth-toggle auth-toggle--tight"><Link to="/forgot-password">Request a new reset link</Link></p>}
      <form onSubmit={submit}>
        <label htmlFor="reset-password">New password</label>
        <input id="reset-password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} placeholder="At least 12 characters" value={password} onChange={(event) => setPassword(event.target.value)} />
        <label htmlFor="reset-confirm">Repeat the new password</label>
        <input id="reset-confirm" type="password" autoComplete="new-password" required minLength={12} maxLength={128} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} />
        <button type="submit" disabled={busy}>{busy ? 'Please wait…' : 'Set new password'}</button>
      </form>
    </AuthCard>
  )
}

export function VerifyEmailPage() {
  const token = useLinkToken()
  const [state, setState] = useState(token ? { busy: true } : { error: 'This page needs the link from your verification email.' })
  const started = useRef(false)

  useEffect(() => {
    // The token is single-use, so confirm it exactly once (React StrictMode runs effects twice in development).
    if (!token || started.current) return
    started.current = true
    authApi.confirmEmail(token)
      .then(({ data }) => setState({ message: data.message }))
      .catch((requestError) => setState({ error: requestError.message || 'Could not confirm the address. Please try again.' }))
  }, [token])

  return (
    <AuthCard title="Confirm your email">
      {state.busy && <p className="auth-description" role="status">Confirming your address…</p>}
      {state.message && <p className="auth-notice" role="status">{state.message}</p>}
      {state.error && <p className="auth-error" role="alert">{state.error}</p>}
      {state.error && <p className="auth-help">Email confirmation is not required to access your account. You can sign in directly below.</p>}
    </AuthCard>
  )
}
