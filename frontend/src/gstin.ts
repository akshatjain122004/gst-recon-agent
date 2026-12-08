import type { StateRow } from './api'
import { en, type Lang, type Strings } from './strings'

/** What the user typed -> what the API stores: no spaces, upper-case. */
export function normaliseGstin(s: string): string {
  return s.replace(/\s+/g, '').toUpperCase()
}

/** "27 – Maharashtra" once the first two characters are a known state code. The API
 *  remains the authority on the full GSTIN (format and check character). */
export function statePreview(gstin: string, states: StateRow[]): string | null {
  const code = normaliseGstin(gstin).slice(0, 2)
  const state = states.find((s) => s.code === code)
  return state ? `${state.code} – ${state.name}` : null
}

type ValidationItem = { loc?: unknown[]; msg?: string }

/** FastAPI 422 `detail` -> { field: message }, dropping pydantic's "Value error, " prefix. */
export function fieldErrors(detail: unknown): Record<string, string> {
  if (!Array.isArray(detail)) return {}
  const out: Record<string, string> = {}
  for (const item of detail as ValidationItem[]) {
    const field = item.loc?.[item.loc.length - 1]
    if (typeof field === 'string' && typeof item.msg === 'string' && !(field in out)) {
      out[field] = item.msg.replace(/^Value error, /, '')
    }
  }
  return out
}

/** An API field error in the user's language: a known API message maps to its
 *  translation; an unknown one is shown as-is in English and generically in Hindi. */
export function translateFieldError(field: string, message: string, t: Strings, lang: Lang): string {
  const key = (Object.keys(en) as (keyof Strings)[]).find((k) => en[k] === message)
  if (key !== undefined) return t[key]
  if (lang === 'en') return message
  return field === 'gstin' ? t.gstinInvalid : t.fieldInvalid
}
