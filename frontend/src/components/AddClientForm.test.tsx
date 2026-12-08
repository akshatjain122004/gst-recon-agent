import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { LangProvider } from '../i18n'
import { en, hi } from '../strings'
import { fakeFetch } from '../test-utils'
import AddClientForm from './AddClientForm'

const STATES = [{ code: '27', name: 'Maharashtra' }]
const CREATED = {
  id: 'c1', name: 'Sharma Traders', gstin: '27AAPFS1234K1Z5', state_code: '27', phone: null, created_at: '2026-12-01T00:00:00Z',
}

function setup() {
  const onCreated = vi.fn()
  const onCancel = vi.fn()
  render(
    <LangProvider>
      <AddClientForm states={STATES} onCreated={onCreated} onCancel={onCancel} />
    </LangProvider>,
  )
  return { onCreated, onCancel }
}

async function fill(gstin: string) {
  await userEvent.type(screen.getByLabelText(en.name), 'Sharma Traders')
  await userEvent.type(screen.getByLabelText(en.gstin), gstin)
}

test('state is read-only and derived from a lower-case GSTIN', async () => {
  const fetch = fakeFetch({ 'POST /api/clients': { status: 201, body: CREATED } })
  const { onCreated } = setup()
  await fill(' 27aapfs1234k1z5 ')
  expect(screen.getByText('27 – Maharashtra')).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: en.state })).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: en.save }))
  await vi.waitFor(() => expect(onCreated).toHaveBeenCalledWith(CREATED))
  expect(JSON.parse(fetch.mock.calls[0][1]?.body as string)).toEqual({
    name: 'Sharma Traders',
    gstin: '27AAPFS1234K1Z5',
    phone: null,
  })
})

test('a duplicate GSTIN shows the API message under GSTIN and keeps the values', async () => {
  fakeFetch({
    'POST /api/clients': { status: 409, body: { detail: 'A client with this GSTIN already exists' } },
  })
  const { onCreated } = setup()
  await fill('27AAPFS1234K1Z5')
  await userEvent.click(screen.getByRole('button', { name: en.save }))
  expect(await screen.findByText('A client with this GSTIN already exists')).toBeInTheDocument()
  expect(screen.getByLabelText(en.name)).toHaveValue('Sharma Traders')
  expect(onCreated).not.toHaveBeenCalled()
})

test('a bad GSTIN shows the validation reason from the API', async () => {
  fakeFetch({
    'POST /api/clients': {
      status: 422,
      body: { detail: [{ loc: ['body', 'gstin'], msg: 'Value error, GSTIN check character is wrong: please re-check for a typo', type: 'value_error' }] },
    },
  })
  setup()
  await fill('27AAPFS1234K1Z6')
  await userEvent.click(screen.getByRole('button', { name: en.save }))
  expect(await screen.findByText('GSTIN check character is wrong: please re-check for a typo')).toBeInTheDocument()
})

test('cancel calls onCancel', async () => {
  const { onCancel } = setup()
  await userEvent.click(screen.getByRole('button', { name: en.cancel }))
  expect(onCancel).toHaveBeenCalled()
})

function setupHindi() {
  localStorage.setItem('gst.lang', 'hi')
  return setup()
}

async function fillHindi(gstin: string) {
  await userEvent.type(screen.getByLabelText(hi.name), 'Sharma Traders')
  await userEvent.type(screen.getByLabelText(hi.gstin), gstin)
  await userEvent.click(screen.getByRole('button', { name: hi.save }))
}

test('in Hindi, a duplicate GSTIN shows the Hindi message', async () => {
  fakeFetch({
    'POST /api/clients': { status: 409, body: { detail: 'A client with this GSTIN already exists' } },
  })
  setupHindi()
  await fillHindi('27AAPFS1234K1Z5')
  expect(await screen.findByText(hi.gstinExists)).toBeInTheDocument()
})

test('in Hindi, a known GSTIN validation reason is translated', async () => {
  fakeFetch({
    'POST /api/clients': {
      status: 422,
      body: { detail: [{ loc: ['body', 'gstin'], msg: 'Value error, GSTIN check character is wrong: please re-check for a typo', type: 'value_error' }] },
    },
  })
  setupHindi()
  await fillHindi('27AAPFS1234K1Z6')
  expect(await screen.findByText(hi.gstinChecksum)).toBeInTheDocument()
})

test('in Hindi, an unknown GSTIN reason falls back to a generic Hindi message', async () => {
  fakeFetch({
    'POST /api/clients': {
      status: 422,
      body: { detail: [{ loc: ['body', 'gstin'], msg: 'Value error, something new', type: 'value_error' }] },
    },
  })
  setupHindi()
  await fillHindi('27AAPFS1234K1Z6')
  expect(await screen.findByText(hi.gstinInvalid)).toBeInTheDocument()
})
