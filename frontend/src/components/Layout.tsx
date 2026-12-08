import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../auth'
import { useT } from '../i18n'
import type { Lang } from '../strings'

const LANGS: { lang: Lang; label: string }[] = [
  { lang: 'en', label: 'EN' },
  { lang: 'hi', label: 'हिं' },
]

export default function Layout({ children }: { children: ReactNode }) {
  const { t, lang, setLang } = useT()
  const { me, logout } = useAuth()
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="flex items-center gap-4 border-b border-slate-200 bg-white px-6 py-3">
        <Link to="/clients" className="font-semibold text-slate-900">
          {t.appTitle}
        </Link>
        <span className="ml-auto text-sm text-slate-600">{me?.full_name}</span>
        <div className="flex overflow-hidden rounded border border-slate-300 text-sm">
          {LANGS.map((l) => (
            <button
              key={l.lang}
              type="button"
              onClick={() => setLang(l.lang)}
              aria-pressed={lang === l.lang}
              className={`px-2 py-1 ${lang === l.lang ? 'bg-slate-900 text-white' : 'bg-white text-slate-700'}`}
            >
              {l.label}
            </button>
          ))}
        </div>
        <button type="button" onClick={logout} className="text-sm text-slate-700 underline">
          {t.logout}
        </button>
      </header>
      <main className="mx-auto max-w-5xl p-6">{children}</main>
    </div>
  )
}
