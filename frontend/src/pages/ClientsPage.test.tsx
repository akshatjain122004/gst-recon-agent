import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { en } from '../strings'
import { fakeFetch, renderAt } from '../test-utils'
import ClientsPage from './ClientsPage'

const STATES = [
  { code: '09', name: 'Uttar Pradesh' },
  { code: '27', name: 'Maharashtra' },
]
const SHARMA = {
  id: 'c1', name: 'Sharma Traders', gstin: '27AAPFS1234K1Z5', state_code: '27', phone: null, created_at: '2026-12-01T00:00:00Z',
}
const GUPTA = {
  id: 'c2', name: 'Gupta Steel', gstin: '09AABCG5678L1Z1', state_code: '09', phone: null, created_at: '2026-12-01T00:00:00Z',
}

function setup(clients: unknown[]) {
  fakeFetch({
    'GET /api/clients': { status: 200, body: clients },
    'GET /api/meta/states': { status: 200, body: STATES },
  })
  renderAt('/clients', { '/clients': <ClientsPage /> })
}

test('lists exactly the clients the API returns, with state names', async () => {
  setup([GUPTA, SHARMA])
  const rows = await screen.findAllByRole('row')
  const body = rows.slice(1).map((r) => within(r).getAllByRole('cell')[0].textContent)
  expect(body).toEqual(['Gupta Steel', 'Sharma Traders'])
  expect(screen.getByText('27 – Maharashtra')).toBeInTheDocument()
  expect(screen.getAllByRole('button', { name: en.open })).toHaveLength(2)
})

test('search filters by name or GSTIN, case-insensitive', async () => {
  setup([GUPTA, SHARMA])
  await screen.findByText('Sharma Traders')
  await userEvent.type(screen.getByPlaceholderText(en.search), 'gupta')
  expect(screen.queryByText('Sharma Traders')).toBeNull()
  await userEvent.clear(screen.getByPlaceholderText(en.search))
  await userEvent.type(screen.getByPlaceholderText(en.search), '27aapf')
  expect(screen.queryByText('Gupta Steel')).toBeNull()
  expect(screen.getByText('Sharma Traders')).toBeInTheDocument()
})

test('search with no hits says so', async () => {
  setup([SHARMA])
  await screen.findByText('Sharma Traders')
  await userEvent.type(screen.getByPlaceholderText(en.search), 'zzz')
  expect(screen.getByText(en.noMatches)).toBeInTheDocument()
})

test('a firm with no clients sees an invitation to add one', async () => {
  setup([])
  expect(await screen.findByText(en.noClients)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: en.addClient })).toBeInTheDocument()
})

test('a newly added client appears in the list', async () => {
  fakeFetch({
    'GET /api/clients': { status: 200, body: [] },
    'GET /api/meta/states': { status: 200, body: STATES },
    'POST /api/clients': { status: 201, body: SHARMA },
  })
  renderAt('/clients', { '/clients': <ClientsPage /> })
  await userEvent.click(await screen.findByRole('button', { name: en.addClient }))
  await userEvent.type(screen.getByLabelText(en.name), 'Sharma Traders')
  await userEvent.type(screen.getByLabelText(en.gstin), SHARMA.gstin)
  await userEvent.click(screen.getByRole('button', { name: en.save }))
  expect(await screen.findByRole('cell', { name: 'Sharma Traders' })).toBeInTheDocument()
  expect(screen.queryByText(en.noClients)).toBeNull()
})
