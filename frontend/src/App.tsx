import { useT } from './i18n'

export default function App() {
  const { t } = useT()
  return <h1 className="p-6 text-xl font-semibold">{t.appTitle}</h1>
}
