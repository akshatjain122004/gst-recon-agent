import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useT } from '../i18n'
import { defaultPeriod, MIN_YEAR, monthName, parsePeriod, toPeriod } from '../period'

const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1)

/** Month + year picker. The latest choice is last month: a month's 2B only exists
 *  after it ends, so the current month cannot be reconciled yet. */
export default function PeriodPicker({ clientId }: { clientId: string }) {
  const { t, lang } = useT()
  const navigate = useNavigate()
  const [latest] = useState(() => parsePeriod(defaultPeriod(new Date()))!)
  const [year, setYear] = useState(latest.year)
  const [month, setMonth] = useState(latest.month)
  const years = Array.from({ length: latest.year - MIN_YEAR + 1 }, (_, i) => latest.year - i)
  const tooLate = (y: number, m: number) => y === latest.year && m > latest.month

  function onYear(y: number) {
    setYear(y)
    if (tooLate(y, month)) setMonth(latest.month)
  }

  const selectClass = 'rounded border border-slate-300 bg-white px-2 py-1 text-sm'
  return (
    <div className="flex items-center gap-2">
      <select aria-label={t.month} value={month} onChange={(e) => setMonth(Number(e.target.value))} className={selectClass}>
        {MONTHS.map((m) => (
          <option key={m} value={m} disabled={tooLate(year, m)}>
            {monthName(m, lang)}
          </option>
        ))}
      </select>
      <select aria-label={t.year} value={year} onChange={(e) => onYear(Number(e.target.value))} className={selectClass}>
        {years.map((y) => (
          <option key={y} value={y}>
            {y}
          </option>
        ))}
      </select>
      <button
        type="button"
        onClick={() => navigate(`/clients/${clientId}/periods/${toPeriod(year, month)}`)}
        className="rounded bg-slate-900 px-3 py-1 text-sm text-white"
      >
        {t.open}
      </button>
    </div>
  )
}
