import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { apiFetch, type Client, type StateRow } from '../api'
import AddClientForm from '../components/AddClientForm'
import { useT } from '../i18n'
import { defaultPeriod } from '../period'

type Loaded = { clients: Client[]; states: StateRow[] }

export default function ClientsPage() {
  const { t } = useT()
  const [data, setData] = useState<Loaded | null>(null)
  const [failed, setFailed] = useState(false)
  const [query, setQuery] = useState('')
  const [adding, setAdding] = useState(false)

  useEffect(() => {
    let live = true
    Promise.all([apiFetch<Client[]>('/clients'), apiFetch<StateRow[]>('/meta/states')])
      .then(([clients, states]) => live && setData({ clients, states }))
      .catch(() => live && setFailed(true))
    return () => {
      live = false
    }
  }, [])

  if (failed) return <p className="text-red-700">{t.loadFailed}</p>
  if (data === null) return <p className="text-slate-500">{t.loading}</p>

  const stateName = (code: string) => data.states.find((s) => s.code === code)?.name ?? ''
  const q = query.trim().toLowerCase()
  const shown = data.clients.filter(
    (c) => q === '' || c.name.toLowerCase().includes(q) || c.gstin.toLowerCase().includes(q),
  )

  function onCreated(client: Client) {
    setData((d) =>
      d && {
        ...d,
        clients: [...d.clients, client].sort((a, b) => a.name.localeCompare(b.name)),
      },
    )
    setAdding(false)
  }

  return (
    <section className="space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-lg font-semibold text-slate-900">{t.clients}</h1>
        {data.clients.length > 0 && (
          <input
            type="search"
            placeholder={t.search}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="ml-auto w-72 rounded border border-slate-300 px-3 py-1.5 text-sm"
          />
        )}
        {!adding && (
          <button
            type="button"
            onClick={() => setAdding(true)}
            className={`${data.clients.length > 0 ? '' : 'ml-auto '}rounded bg-slate-900 px-3 py-1.5 text-sm text-white`}
          >
            {t.addClient}
          </button>
        )}
      </div>

      {adding && <AddClientForm states={data.states} onCreated={onCreated} onCancel={() => setAdding(false)} />}

      {data.clients.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 p-6 text-center text-slate-600">{t.noClients}</p>
      ) : shown.length === 0 ? (
        <p className="text-slate-600">{t.noMatches}</p>
      ) : (
        <table className="w-full overflow-hidden rounded-lg bg-white text-sm shadow-sm">
          <thead className="bg-slate-100 text-left text-slate-600">
            <tr>
              <th className="px-3 py-2">{t.name}</th>
              <th className="px-3 py-2">{t.gstin}</th>
              <th className="px-3 py-2">{t.state}</th>
              <th className="px-3 py-2">{t.period}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((c) => (
              <tr key={c.id} className="border-t border-slate-100">
                <td className="px-3 py-2 font-medium text-slate-900">{c.name}</td>
                <td className="px-3 py-2 font-mono">{c.gstin}</td>
                <td className="px-3 py-2">{`${c.state_code} – ${stateName(c.state_code)}`}</td>
                <td className="px-3 py-2">
                  <Link to={`/clients/${c.id}/periods/${defaultPeriod(new Date())}`} className="underline">
                    {t.open}
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
