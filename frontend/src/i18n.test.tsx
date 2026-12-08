import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { LangProvider, useT } from './i18n'
import { en, hi } from './strings'

function Probe() {
  const { t, setLang } = useT()
  return (
    <>
      <h1>{t.appTitle}</h1>
      <button onClick={() => setLang('hi')}>switch</button>
    </>
  )
}

test('defaults to English', () => {
  render(<LangProvider><Probe /></LangProvider>)
  expect(screen.getByRole('heading')).toHaveTextContent(en.appTitle)
})

test('switching to Hindi re-renders and is remembered', async () => {
  render(<LangProvider><Probe /></LangProvider>)
  await userEvent.click(screen.getByText('switch'))
  expect(screen.getByRole('heading')).toHaveTextContent(hi.appTitle)
  expect(localStorage.getItem('gst.lang')).toBe('hi')
})

test('a remembered choice is used on load', () => {
  localStorage.setItem('gst.lang', 'hi')
  render(<LangProvider><Probe /></LangProvider>)
  expect(screen.getByRole('heading')).toHaveTextContent(hi.appTitle)
})
