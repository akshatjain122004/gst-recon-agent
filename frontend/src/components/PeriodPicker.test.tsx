import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { en } from '../strings'
import { renderAt } from '../test-utils'
import PeriodPicker from './PeriodPicker'
import { useParams } from 'react-router'

function Where() {
  const { period } = useParams()
  return <p>at {period}</p>
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(2026, 11, 9))
})
afterEach(() => vi.useRealTimers())

const routes = { '/': <PeriodPicker clientId="c1" />, '/clients/:clientId/periods/:period': <Where /> }

test('defaults to last month', () => {
  renderAt('/', routes)
  expect(screen.getByLabelText(en.month)).toHaveValue('11')
  expect(screen.getByLabelText(en.year)).toHaveValue('2026')
})

test('opening a chosen month navigates to its page', async () => {
  renderAt('/', routes)
  await userEvent.selectOptions(screen.getByLabelText(en.month), '10')
  await userEvent.click(screen.getByRole('button', { name: en.open }))
  expect(screen.getByText('at 202610')).toBeInTheDocument()
})

test('future months cannot be picked', () => {
  renderAt('/', routes)
  expect(screen.getByRole('option', { name: 'December' })).toBeDisabled()
  expect(screen.getByRole('option', { name: 'November' })).toBeEnabled()
  expect(screen.queryByRole('option', { name: '2027' })).toBeNull()
  expect(screen.getByRole('option', { name: '2017' })).toBeInTheDocument()
})

test('switching to an earlier year re-enables every month', async () => {
  renderAt('/', routes)
  await userEvent.selectOptions(screen.getByLabelText(en.year), '2025')
  expect(screen.getByRole('option', { name: 'December' })).toBeEnabled()
})
