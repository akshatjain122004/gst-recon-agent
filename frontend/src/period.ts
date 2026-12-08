import type { Lang } from './strings'

// A tax period is a month, stored as YYYYMM. GST started in July 2017.
const MIN_YEAR = 2017
const MAX_YEAR = 2099

export type ParsedPeriod = { year: number; month: number }

export function toPeriod(year: number, month: number): string {
  return `${year}${String(month).padStart(2, '0')}`
}

/** The month before `today`: the month a CA firm is usually reconciling. */
export function defaultPeriod(today: Date): string {
  const d = new Date(today.getFullYear(), today.getMonth() - 1, 1)
  return toPeriod(d.getFullYear(), d.getMonth() + 1)
}

export function parsePeriod(s: string): ParsedPeriod | null {
  if (!/^\d{6}$/.test(s)) return null
  const year = Number(s.slice(0, 4))
  const month = Number(s.slice(4))
  if (year < MIN_YEAR || year > MAX_YEAR || month < 1 || month > 12) return null
  return { year, month }
}

export function monthName(month: number, lang: Lang): string {
  const locale = lang === 'hi' ? 'hi-IN' : 'en-IN'
  return new Intl.DateTimeFormat(locale, { month: 'long' }).format(new Date(2000, month - 1, 1))
}

export function formatPeriod(period: string, lang: Lang): string {
  const p = parsePeriod(period)
  if (p === null) return period
  return `${monthName(p.month, lang)} ${p.year}`
}

export { MIN_YEAR }
