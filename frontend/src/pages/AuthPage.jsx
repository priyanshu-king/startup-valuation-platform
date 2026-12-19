import { useEffect, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import PasswordInput from '@/components/auth/PasswordInput'
import { useAuth } from '@/contexts/AuthContext'
import { authApi } from '@/services/api'
import { authPayload, NAME_MAX_LENGTH, resolveReturnTo, validateFullName } from '@/services/authPayload'

export default function AuthPage({ initialMode = 'login' }) {
  const register = initialMode === 'register'
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [nameError, setNameError] = useState('')
  const [notice, setNotice] = useState('')
  const [unverified, setUnverified] = useState(false)
  const [pendingEmail, setPendingEmail] = useState('')
  const { user, loading, error: sessionError, clearError, login } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const returnTo = resolveReturnTo(location.state?.from)

  useEffect(() => {
    setError('')
    setNameError('')
    setNotice('')
    setUnverified(false)
    setPendingEmail('')
    clearError()
  }, [initialMode, clearError])

  if (loading) return <main className="auth-loading" role="status">Checking your secure session…</main>
  if (user) return <Navigate to={returnTo} replace />

  async function submit(event) {
    event.preventDefault()
    setError('')
    setNameError('')
    setNotice('')
    setUnverified(false)
    clearError()

    if (register) {
      const fullNameIssue = validateFullName(name)
      if (fullNameIssue) {
        setNameError(fullNameIssue)
        return
      }
    }

    setSubmitting(true)
    const normalizedEmail = email.trim().toLowerCase()
    try {
      const result = await login(authPayload({ email: normalizedEmail, password, name }, register), register)
      if (result?.pending) {
        if (result.emailSent === false) {
          setError(result.message)
          setUnverified(true)
        } else {
          setNotice(result.message)
          setName('')
        }
        setPendingEmail(normalizedEmail)
        setPassword('')
        return
      }
      navigate(returnTo, { replace: true })
    } catch (requestError) {
      const isUnverified = requestError.code === 'email_not_verified'
      setUnverified(isUnverified)
      if (isUnverified) setPendingEmail(normalizedEmail)
      setError(requestError.message || 'Authentication failed. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  async function resend() {
    const targetEmail = (pendingEmail || email).trim().toLowerCase()
    if (!targetEmail) {
      setError('Enter your email address above before requesting a verification link.')
      return
    }
    setSubmitting(true)
    setError('')
    clearError()
    try {
      const { data } = await authApi.resendVerification(targetEmail)
      setUnverified(false)
      setNotice(data.message)
    } catch (requestError) {
      setError(requestError.message || 'Could not send a new verification email. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const showResend = unverified || Boolean(pendingEmail && notice)

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <Link to="/" className="auth-brand">Startup <strong>Valuation</strong></Link>
        <p className="auth-eyebrow">PRIVATE FOUNDER WORKSPACE</p>
        <h1 id="auth-title">{register ? 'Create your account' : 'Sign in'}</h1>
        <p className="auth-description">Saved valuations and reports are private to your account.</p>
        {notice && <p className="auth-notice" role="status">{notice}</p>}
        {(error || sessionError) && <p className="auth-error" role="alert">{error || sessionError}</p>}
        {showResend && (
          <p className="auth-toggle auth-toggle--tight">
            <button type="button" className="auth-resend-btn" onClick={resend} disabled={submitting}>
              {submitting ? 'Sending…' : 'Resend verification email'}
            </button>
          </p>
        )}
        <form onSubmit={submit} noValidate={false}>
          {register && (
            <>
              <label htmlFor="auth-name">
                Full name <span className="auth-required" aria-hidden="true">*</span>
              </label>
              <input
                id="auth-name"
                name="display_name"
                type="text"
                autoComplete="name"
                required
                aria-required="true"
                aria-invalid={nameError ? 'true' : undefined}
                aria-describedby={nameError ? 'auth-name-error' : undefined}
                maxLength={NAME_MAX_LENGTH}
                placeholder="Enter your full name"
                value={name}
                onChange={(event) => {
                  setName(event.target.value)
                  if (nameError) setNameError('')
                }}
              />
              {nameError && <p id="auth-name-error" className="auth-field-error" role="alert">{nameError}</p>}
            </>
          )}
          <label htmlFor="auth-email">Email address</label>
          <input
            id="auth-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            maxLength={320}
            placeholder="name@company.com"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <label htmlFor="auth-password">Password</label>
          <PasswordInput
            id="auth-password"
            name="password"
            autoComplete={register ? 'new-password' : 'current-password'}
            required
            minLength={register ? 12 : 1}
            maxLength={128}
            placeholder={register ? 'At least 12 characters' : 'Enter your password'}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          {register
            ? <p className="auth-help">Use at least 12 characters. We will email you a link to confirm your address before you sign in.</p>
            : <p className="auth-help auth-help--link"><Link to="/forgot-password">Forgot your password?</Link></p>}
          <button type="submit" disabled={submitting}>
            {submitting ? 'Please wait…' : register ? 'Create account' : 'Sign in'}
          </button>
        </form>
        <p className="auth-toggle">
          {register ? 'Already have an account?' : "Don't have an account?"}{' '}
          <Link to={register ? '/login' : '/signup'} state={location.state}>
            {register ? 'Sign in' : 'Create one'}
          </Link>
        </p>
        <p className="auth-security">Your session uses a revocable HttpOnly cookie. Do not reuse a password from another service.</p>
      </section>
    </main>
  )
}
