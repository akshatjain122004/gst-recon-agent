import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, apiFetch, type Client } from '../api'
import { useT } from '../i18n'
import { formatPeriod, parsePeriod } from '../period'

type State = { status: 'loading' } | { status: 'ok'; client: Client } | { status: 'notFound' } | { status: 'failed' }

/** One client's month. Placeholder until 4.2 adds uploads and reconciliation. */
export default function PeriodPage() {
  const { t, lang } = useT()
  const { clientId = '', period = '' } = useParams()
  const valid = parsePeriod(period) !== null
  const [state, setState] = useState<State>({ status: 'loading' })

  useEffect(() => {
    if (!valid) return
    let live = true
    apiFetch<Client>(`/clients/${encodeURIComponent(clientId)}`)
      .then((client) => live && setState({ status: 'ok', client }))
      .catch((err: unknown) => {
        if (!live) return
        // 404 for an unknown id, a malformed id (422), or another firm's client.
        const missing = err instanceof ApiError && (err.status === 404 || err.status === 422)
        setState({ status: missing ? 'notFound' : 'failed' })
      })
    return () => {
      live = false
    }
  }, [clientId, valid])

  const back = (
    <Link to="/clients" className="text-sm underline">
      {t.backToClients}
    </Link>
  )

  if (!valid)
    return (
      <div className="space-y-2">
        <p className="text-red-700">{t.invalidPeriod}</p>
        {back}
      </div>
    )
  if (state.status === 'loading') return <p className="text-slate-500">{t.loading}</p>
  if (state.status !== 'ok')
    return (
      <div className="space-y-2">
        <p className="text-red-700">{state.status === 'notFound' ? t.clientNotFound : t.loadFailed}</p>
        {back}
      </div>
    )

  const { client } = state
  return (
    <section className="space-y-3">
      {back}
      <h1 className="text-lg font-semibold text-slate-900">
        {client.name} · {formatPeriod(period, lang)}
      </h1>
      <p className="font-mono text-sm text-slate-600">{client.gstin}</p>
      <p className="rounded border border-dashed border-slate-300 p-6 text-slate-600">{t.periodComingSoon}</p>
    </section>
  )
}
