import { useState, type FormEvent } from 'react'
import { ApiError, apiFetch, type Client, type StateRow } from '../api'
import { fieldErrors, normaliseGstin, statePreview, translateFieldError } from '../gstin'
import { useT } from '../i18n'

type Props = {
  states: StateRow[]
  onCreated: (client: Client) => void
  onCancel: () => void
}

const inputClass = 'mt-1 w-full rounded border border-slate-300 px-3 py-2'

export default function AddClientForm({ states, onCreated, onCancel }: Props) {
  const { t, lang } = useT()
  const [name, setName] = useState('')
  const [gstin, setGstin] = useState('')
  const [phone, setPhone] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const preview = statePreview(gstin, states)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setErrors({})
    try {
      const client = await apiFetch<Client>('/clients', {
        method: 'POST',
        json: { name: name.trim(), gstin: normaliseGstin(gstin), phone: phone.trim() || null },
      })
      onCreated(client)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setErrors({ gstin: t.gstinExists })
      } else if (err instanceof ApiError && err.status === 422) {
        const byField = Object.fromEntries(
          Object.entries(fieldErrors(err.detail)).map(([f, msg]) => [f, translateFieldError(f, msg, t, lang)]),
        )
        setErrors(Object.keys(byField).length > 0 ? byField : { form: t.loadFailed })
      } else {
        setErrors({ form: t.loadFailed })
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
      <label className="block text-sm">
        <span className="text-slate-700">{t.name}</span>
        <input required value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
        {errors.name && <span className="text-sm text-red-700">{errors.name}</span>}
      </label>
      <label className="block text-sm">
        <span className="text-slate-700">{t.gstin}</span>
        <input
          required
          value={gstin}
          maxLength={20}
          onChange={(e) => setGstin(e.target.value)}
          className={`${inputClass} font-mono uppercase`}
        />
        {errors.gstin && <span className="text-sm text-red-700">{errors.gstin}</span>}
      </label>
      <div className="text-sm">
        <span className="text-slate-700">{t.state}</span>
        <p className="mt-1 text-slate-900">{preview ?? '—'}</p>
        <p className="text-xs text-slate-500">{t.stateFromGstin}</p>
      </div>
      <label className="block text-sm">
        <span className="text-slate-700">{t.phone}</span>
        <input value={phone} onChange={(e) => setPhone(e.target.value)} className={inputClass} />
        {errors.phone && <span className="text-sm text-red-700">{errors.phone}</span>}
      </label>
      {errors.form && (
        <p role="alert" className="text-sm text-red-700">
          {errors.form}
        </p>
      )}
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className="rounded bg-slate-900 px-4 py-2 text-white disabled:opacity-60">
          {t.save}
        </button>
        <button type="button" onClick={onCancel} className="rounded border border-slate-300 px-4 py-2">
          {t.cancel}
        </button>
      </div>
    </form>
  )
}
