import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { RequireAuth } from '../auth'
import { en } from '../strings'
import { fakeFetch, ME, renderAt } from '../test-utils'
import LoginPage from './LoginPage'

const routes = {
  '/login': <LoginPage />,
  '/clients': (
    <RequireAuth>
      <p>clients page</p>
    </RequireAuth>
  ),
}

async function fillAndSubmit(password: string) {
  await userEvent.type(screen.getByLabelText(en.email), 'a@demo.test')
  await userEvent.type(screen.getByLabelText(en.password), password)
  await userEvent.click(screen.getByRole('button', { name: en.login }))
}

test('wrong password shows an error and stays on the login page', async () => {
  fakeFetch({ 'POST /api/auth/login': { status: 401, body: { detail: 'Incorrect email or password' } } })
  renderAt('/login', routes)
  await fillAndSubmit('bad')
  expect(await screen.findByText(en.loginFailed)).toBeInTheDocument()
  expect(screen.getByLabelText(en.email)).toHaveValue('a@demo.test')
})

test('successful login goes to /clients', async () => {
  fakeFetch({
    'POST /api/auth/login': { status: 200, body: { access_token: 'tok' } },
    'GET /api/auth/me': { status: 200, body: ME },
  })
  renderAt('/login', routes)
  await fillAndSubmit('pw')
  expect(await screen.findByText('clients page')).toBeInTheDocument()
})

test('an unauthenticated visit to a protected page lands on login', async () => {
  renderAt('/clients', routes)
  expect(await screen.findByRole('button', { name: en.login })).toBeInTheDocument()
})

test('an expired session shows the session-expired message', async () => {
  renderAt('/login', routes, { expired: true })
  expect(await screen.findByText(en.sessionExpired)).toBeInTheDocument()
})

test('a 401 mid-session sends the user to login with the expired message', async () => {
  sessionStorage.setItem('gst.token', 'old')
  fakeFetch({ 'GET /api/auth/me': { status: 401, body: { detail: 'Not authenticated' } } })
  renderAt('/clients', routes)
  expect(await screen.findByText(en.sessionExpired)).toBeInTheDocument()
})
