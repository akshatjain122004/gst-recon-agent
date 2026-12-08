import { screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { en } from '../strings'
import { fakeFetch, renderAt } from '../test-utils'
import PeriodPage from './PeriodPage'

const SHARMA = {
  id: 'c1', name: 'Sharma Traders', gstin: '27AAPFS1234K1Z5', state_code: '27', phone: null, created_at: '2026-12-01T00:00:00Z',
}
const routes = { '/clients/:clientId/periods/:period': <PeriodPage />, '/clients': <p>client list</p> }

test.each(['202613', 'abc', '2026-10'])('an invalid month (%s) shows a message and calls no API', async (bad) => {
  const fetch = fakeFetch({})
  renderAt(`/clients/c1/periods/${bad}`, routes)
  expect(await screen.findByText(en.invalidPeriod)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: en.backToClients })).toHaveAttribute('href', '/clients')
  expect(fetch).not.toHaveBeenCalled()
})

test('a valid month shows the client and the month', async () => {
  fakeFetch({ 'GET /api/clients/c1': { status: 200, body: SHARMA } })
  renderAt('/clients/c1/periods/202610', routes)
  const heading = await screen.findByRole('heading')
  expect(heading).toHaveTextContent('Sharma Traders')
  expect(heading).toHaveTextContent('October 2026')
  expect(screen.getByText(SHARMA.gstin)).toBeInTheDocument()
  expect(screen.getByText(en.periodComingSoon)).toBeInTheDocument()
})

test("another firm's (or unknown) client shows not found", async () => {
  fakeFetch({ 'GET /api/clients/c9': { status: 404, body: { detail: 'Client not found' } } })
  renderAt('/clients/c9/periods/202610', routes)
  expect(await screen.findByText(en.clientNotFound)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: en.backToClients })).toBeInTheDocument()
})
