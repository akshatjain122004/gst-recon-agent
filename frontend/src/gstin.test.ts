import { expect, test } from 'vitest'
import { fieldErrors, normaliseGstin, statePreview } from './gstin'

const states = [
  { code: '09', name: 'Uttar Pradesh' },
  { code: '27', name: 'Maharashtra' },
]

test('normaliseGstin trims, removes spaces and upper-cases', () => {
  expect(normaliseGstin(' 27abcde1234f1z5 ')).toBe('27ABCDE1234F1Z5')
  expect(normaliseGstin('27 ABCDE 1234F1Z5')).toBe('27ABCDE1234F1Z5')
})

test('statePreview names the state once two digits are known', () => {
  expect(statePreview('27ab', states)).toBe('27 – Maharashtra')
  expect(statePreview(' 09', states)).toBe('09 – Uttar Pradesh')
})

test('statePreview is null for unknown or incomplete codes', () => {
  expect(statePreview('99', states)).toBeNull()
  expect(statePreview('2', states)).toBeNull()
  expect(statePreview('', states)).toBeNull()
})

test('fieldErrors maps FastAPI 422 details to body fields without the pydantic prefix', () => {
  const detail = [
    { loc: ['body', 'gstin'], msg: 'Value error, GSTIN must be exactly 15 characters', type: 'value_error' },
    { loc: ['body', 'name'], msg: 'String should have at least 1 character', type: 'string_too_short' },
  ]
  expect(fieldErrors(detail)).toEqual({
    gstin: 'GSTIN must be exactly 15 characters',
    name: 'String should have at least 1 character',
  })
  expect(fieldErrors('not a list')).toEqual({})
})
