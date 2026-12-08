import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { ApiError, login } from '../api'
import { useAuth } from '../auth'
import { useT } from '../i18n'

export default function LoginPage() {
  const { t } = useT()
  const { me, refresh } = useAuth()
  const navigate = useNavigate()
  const expired = (useLocation().state as { expired?: boolean } | null)?.expired === true
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (me !== null) return <Navigate to="/clients" replace />

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
      await refresh()
      navigate('/clients', { replace: true })
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? t.loginFailed : t.loadFailed)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
      <form onSubmit={onSubmit} className="w-full max-w-sm space-y-4 rounded-lg bg-white p-6 shadow">
        <h1 className="text-xl font-semibold text-slate-900">{t.appTitle}</h1>
        {expired && error === null && (
          <p className="rounded bg-amber-50 p-2 text-sm text-amber-800">{t.sessionExpired}</p>
        )}
        <label className="block text-sm">
          <span className="text-slate-700">{t.email}</span>
          <input
            type="email"
            required
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
          />
        </label>
        <label className="block text-sm">
          <span className="text-slate-700">{t.password}</span>
          <input
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
          />
        </label>
        {error !== null && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded bg-slate-900 py-2 font-medium text-white disabled:opacity-60"
        >
          {t.login}
        </button>
      </form>
    </main>
  )
}
