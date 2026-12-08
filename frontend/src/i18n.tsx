import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'
import { STRINGS, type Lang, type Strings } from './strings'

const LANG_KEY = 'gst.lang'

type LangContextValue = { t: Strings; lang: Lang; setLang: (lang: Lang) => void }

const LangContext = createContext<LangContextValue | null>(null)

function storedLang(): Lang {
  return localStorage.getItem(LANG_KEY) === 'hi' ? 'hi' : 'en'
}

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(storedLang)
  const setLang = useCallback((next: Lang) => {
    localStorage.setItem(LANG_KEY, next)
    setLangState(next)
  }, [])
  const value = useMemo(() => ({ t: STRINGS[lang], lang, setLang }), [lang, setLang])
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>
}

// oxlint-disable-next-line react/only-export-components -- hook lives beside its provider
export function useT(): LangContextValue {
  const ctx = useContext(LangContext)
  if (ctx === null) throw new Error('useT must be used inside <LangProvider>')
  return ctx
}
