import { expect, test, vi } from 'vitest'
import { ApiError, apiFetch, getToken, login } from './api'
import { fakeFetch } from './test-utils'

test('login stores the token in sessionStorage only', async () => {
  const fetch = fakeFetch({ 'POST /api/auth/login': { status: 200, body: { access_token: 'tok' } } })
  await login('a@demo.test', 'pw')
  expect(sessionStorage.getItem('gst.token')).toBe('tok')
  expect(localStorage.length).toBe(0)
  const body = fetch.mock.calls[0][1]?.body as URLSearchParams
  expect(body.get('username')).toBe('a@demo.test')
  expect(body.get('password')).toBe('pw')
})

test('login with wrong password throws a 401 ApiError and stores nothing', async () => {
  fakeFetch({ 'POST /api/auth/login': { status: 401, body: { detail: 'Incorrect email or password' } } })
  await expect(login('a@demo.test', 'bad')).rejects.toMatchObject({ status: 401 })
  expect(getToken()).toBeNull()
})

test('apiFetch sends the bearer token to the /api-prefixed path', async () => {
  sessionStorage.setItem('gst.token', 'tok')
  const fetch = fakeFetch({ 'GET /api/clients': { status: 200, body: [] } })
  expect(await apiFetch('/clients')).toEqual([])
  const headers = new Headers(fetch.mock.calls[0][1]?.headers)
  expect(headers.get('Authorization')).toBe('Bearer tok')
})

test('apiFetch sends a JSON body', async () => {
  sessionStorage.setItem('gst.token', 'tok')
  const fetch = fakeFetch({ 'POST /api/clients': { status: 201, body: { id: 'c1' } } })
  await apiFetch('/clients', { method: 'POST', json: { name: 'X' } })
  const init = fetch.mock.calls[0][1]
  expect(init?.body).toBe('{"name":"X"}')
  expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
})

test('a 401 clears the token and fires gst:unauthorized', async () => {
  sessionStorage.setItem('gst.token', 'tok')
  fakeFetch({ 'GET /api/clients': { status: 401, body: { detail: 'Not authenticated' } } })
  const listener = vi.fn()
  window.addEventListener('gst:unauthorized', listener)
  const err = await apiFetch('/clients').catch((e: unknown) => e)
  window.removeEventListener('gst:unauthorized', listener)
  expect(err).toBeInstanceOf(ApiError)
  expect((err as ApiError).status).toBe(401)
  expect(getToken()).toBeNull()
  expect(listener).toHaveBeenCalledTimes(1)
})

test('other errors keep the token and carry the detail', async () => {
  sessionStorage.setItem('gst.token', 'tok')
  fakeFetch({ 'POST /api/clients': { status: 409, body: { detail: 'dup' } } })
  const err = (await apiFetch('/clients', { method: 'POST', json: {} }).catch((e: unknown) => e)) as ApiError
  expect(err.status).toBe(409)
  expect(err.detail).toBe('dup')
  expect(getToken()).toBe('tok')
})
