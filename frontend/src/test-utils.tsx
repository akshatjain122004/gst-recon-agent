// Test-only helpers: a fake `fetch` keyed by "METHOD /path", and a render wrapper.
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { vi } from 'vitest'
import { AuthProvider } from './auth'
import { LangProvider } from './i18n'

export type FakeResponse = { status: number; body?: unknown }

export function fakeFetch(routes: Record<string, FakeResponse | ((init?: RequestInit) => FakeResponse)>) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url}`
    const route = routes[key]
    if (route === undefined) throw new Error(`unexpected fetch: ${key}`)
    const { status, body } = typeof route === 'function' ? route(init) : route
    return new Response(body === undefined ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

export const ME = {
  id: 'u1',
  firm_id: 'f1',
  email: 'a@demo.test',
  full_name: 'Asha Staff',
  role: 'staff',
}

/** Render `routes` inside the app's providers, starting at `path`. */
export function renderAt(path: string, routes: Record<string, ReactElement>, state?: unknown) {
  return render(
    <LangProvider>
      <MemoryRouter initialEntries={[{ pathname: path, state }]}>
        <AuthProvider>
          <Routes>
            {Object.entries(routes).map(([p, el]) => (
              <Route key={p} path={p} element={el} />
            ))}
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </LangProvider>,
  )
}
