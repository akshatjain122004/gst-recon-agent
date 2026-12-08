import { expect, test } from 'vitest'
import { defaultPeriod, formatPeriod, parsePeriod } from './period'

test('default period is the month before today', () => {
  expect(defaultPeriod(new Date(2026, 11, 9))).toBe('202611')
})

test('default period in January is December of the previous year', () => {
  expect(defaultPeriod(new Date(2027, 0, 15))).toBe('202612')
})

test('parsePeriod accepts YYYYMM', () => {
  expect(parsePeriod('202610')).toEqual({ year: 2026, month: 10 })
})

test.each(['202613', '202600', 'abc', '20261', '2026100', '201612', '210001'])(
  'parsePeriod rejects %s',
  (bad) => {
    expect(parsePeriod(bad)).toBeNull()
  },
)

test('formatPeriod in English', () => {
  expect(formatPeriod('202610', 'en')).toBe('October 2026')
})

test('formatPeriod in Hindi', () => {
  expect(formatPeriod('202610', 'hi')).toBe('अक्टूबर 2026')
})
