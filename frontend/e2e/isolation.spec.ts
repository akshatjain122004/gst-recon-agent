// Phase 4.1 "Done when": a staff user sees only their own firm's clients.
import { expect, test, type Page } from '@playwright/test'

const PASSWORD = process.env.E2E_PASSWORD ?? ''

test.beforeAll(() => {
  if (!PASSWORD) throw new Error('Set E2E_PASSWORD to the DEV_SEED_PASSWORD used for `python -m app.devseed`')
})

async function logIn(page: Page, email: string) {
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page).toHaveURL(/\/clients$/)
}

async function clientNames(page: Page): Promise<string[]> {
  const cells = page.locator('tbody tr td:first-child')
  await expect(cells.first()).toBeVisible()
  return cells.allTextContents()
}

test('firm A sees only its own clients and can open a month', async ({ page }) => {
  await logIn(page, 'a@demo.test')
  expect(await clientNames(page)).toEqual(['Gupta Steel', 'Sharma Traders'])
  await expect(page.getByText('Verma Textiles')).toHaveCount(0)

  const row = page.locator('tbody tr', { hasText: 'Sharma Traders' })
  await row.getByRole('button', { name: 'Open' }).click()
  await expect(page).toHaveURL(/\/clients\/[0-9a-f-]+\/periods\/\d{6}$/)
  await expect(page.getByRole('heading')).toContainText('Sharma Traders')
})

test('firm B sees only its own clients and cannot open firm A’s client by URL', async ({ page, request }) => {
  // Find a Firm A client id straight from the API, as Firm A.
  const tokenResp = await request.post('/api/auth/login', {
    form: { username: 'a@demo.test', password: PASSWORD },
  })
  const { access_token } = (await tokenResp.json()) as { access_token: string }
  const firmA = (await (
    await request.get('/api/clients', { headers: { Authorization: `Bearer ${access_token}` } })
  ).json()) as { id: string }[]
  expect(firmA.length).toBeGreaterThan(0)

  await logIn(page, 'b@demo.test')
  expect(await clientNames(page)).toEqual(['Verma Textiles'])

  await page.goto(`/clients/${firmA[0].id}/periods/202610`)
  await expect(page.getByText('Client not found.')).toBeVisible()
  await expect(page.getByText('Gupta Steel')).toHaveCount(0)
  await expect(page.getByText('Sharma Traders')).toHaveCount(0)
})
