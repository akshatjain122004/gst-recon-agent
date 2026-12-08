import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { RequireAuth } from '../auth'
import LoginPage from '../pages/LoginPage'
import { en, hi } from '../strings'
import { fakeFetch, ME, renderAt } from '../test-utils'
import Layout from './Layout'

const routes = {
  '/login': <LoginPage />,
  '/clients': (
    <RequireAuth>
      <Layout>
        <p>body</p>
      </Layout>
    </RequireAuth>
  ),
}

test('header shows the user, switches language and logs out', async () => {
  sessionStorage.setItem('gst.token', 'tok')
  fakeFetch({ 'GET /api/auth/me': { status: 200, body: ME } })
  renderAt('/clients', routes)
  expect(await screen.findByText('Asha Staff')).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'हिं' }))
  expect(screen.getByRole('link', { name: hi.appTitle })).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: hi.logout }))
  expect(sessionStorage.getItem('gst.token')).toBeNull()
  expect(await screen.findByRole('button', { name: hi.login })).toBeInTheDocument()
  expect(screen.queryByText(hi.sessionExpired)).toBeNull()
  expect(en.logout).not.toBe(hi.logout)
})
