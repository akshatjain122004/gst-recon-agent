import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Navigate } from 'react-router'
import { apiFetch, clearToken, getToken, UNAUTHORIZED_EVENT, type Me } from './api'
import { useT } from './i18n'

type AuthValue = {
  me: Me | null
  loading: boolean
  /** True after the API rejected a token we had: the session expired. */
  expired: boolean
  refresh: () => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState<boolean>(() => getToken() !== null)
  const [expired, setExpired] = useState(false)

  // Every setState here happens after an await, so calling it from an effect is safe.
  const loadMe = useCallback(async () => {
    try {
      const user = await apiFetch<Me>('/auth/me')
      setMe(user)
      setExpired(false)
    } catch {
      setMe(null) // a 401 also fires UNAUTHORIZED_EVENT, which sets `expired`
    } finally {
      setLoading(false)
    }
  }, [])

  const refresh = useCallback(async () => {
    setLoading(true)
    await loadMe()
  }, [loadMe])

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- loadMe only sets state after an await
    if (getToken() !== null) void loadMe()
  }, [loadMe])

  useEffect(() => {
    const onUnauthorized = () => {
      setMe(null)
      setExpired(true)
    }
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [])

  const logout = useCallback(() => {
    clearToken()
    setMe(null)
    setExpired(false)
  }, [])

  const value = useMemo(
    () => ({ me, loading, expired, refresh, logout }),
    [me, loading, expired, refresh, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// oxlint-disable-next-line react/only-export-components -- hook lives beside its provider
export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext)
  if (ctx === null) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading, expired } = useAuth()
  const { t } = useT()
  if (loading) return <p className="p-6 text-slate-500">{t.loading}</p>
  if (me === null) return <Navigate to="/login" replace state={{ expired }} />
  return <>{children}</>
}
