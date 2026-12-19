import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { accountApi, authApi, setApiCsrfToken } from '@/services/api'
import { applyTheme, fromServerPreferences, resetSettings, saveSettings } from '@/services/userSettings'

const AuthContext = createContext(null)

/** Copy server-side preferences into the local cache used by the tools. */
async function syncPreferences() {
  try {
    const { data } = await accountApi.get()
    const settings = fromServerPreferences(data.preferences)
    saveSettings(settings)
    applyTheme(settings.appearance.theme)
  } catch {
    // Preferences are optional for rendering; tools fall back to defaults.
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const applySession = useCallback((response) => {
    setUser(response.user)
    setApiCsrfToken(response.csrf_token)
    setError('')
  }, [])

  useEffect(() => {
    let active = true
    authApi.session()
      .then(async ({ data }) => {
        if (!active) return
        if (data.authenticated) {
          applySession(data)
          await syncPreferences()
        } else {
          setApiCsrfToken('')
        }
      })
      .catch((requestError) => {
        setApiCsrfToken('')
        if (active) setError(requestError.message || 'Could not verify the current session.')
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [applySession])

  const clearError = useCallback(() => setError(''), [])

  const login = useCallback(async (credentials, register = false) => {
    const { data } = await (register ? authApi.register(credentials) : authApi.login(credentials))
    // Where email verification is required, registering does not sign in yet.
    if (data?.verification_required) {
      return { pending: true, message: data.message, emailSent: data.email_sent !== false }
    }
    // Verify the browser actually persisted and sent back the HttpOnly session cookie
    // before marking the user signed in, so protected routes cannot bounce back to /login.
    const { data: sessionCheck } = await authApi.session()
    if (!sessionCheck?.authenticated) {
      setApiCsrfToken('')
      setUser(null)
      throw new Error('Sign-in succeeded, but your browser did not keep the session cookie. Allow cookies for this site and try again.')
    }
    applySession(sessionCheck)
    await syncPreferences()
    return sessionCheck.user
  }, [applySession])

  const clearLocal = useCallback(() => {
    setApiCsrfToken('')
    setUser(null)
    resetSettings()
    applyTheme('system')
  }, [])

  const logout = useCallback(async () => {
    await authApi.logout()
    clearLocal()
  }, [clearLocal])

  const updateUser = useCallback((changes) => setUser((current) => (current ? { ...current, ...changes } : current)), [])

  const value = useMemo(() => ({
    user, loading, error, clearError, login, logout, clearLocal, updateUser,
  }), [user, loading, error, clearError, login, logout, clearLocal, updateUser])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider.')
  return context
}
