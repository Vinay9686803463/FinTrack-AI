import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
test.use({ actionTimeout: 8000 })

function monthDate(monthsBack, day = 1) {
  const now = new Date()
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - monthsBack, day))
  return d.toISOString().slice(0, 10)
}

async function apiClient(page, email, password) {
  const res = await page.request.post(`${api}/auth/login`, {
    headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' },
    data: { email, password },
  })
  expect(res.status()).toBe(200)
  const token = (await res.json()).access_token
  const headers = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  return {
    async post(path, data) {
      const response = await page.request.post(`${api}${path}`, { headers, data })
      expect(response.status(), `${path}: ${await response.text()}`).toBe(201)
      return response.json()
    },
    async get(path) {
      const response = await page.request.get(`${api}${path}`, { headers })
      expect(response.status(), `${path}: ${await response.text()}`).toBe(200)
      return response.json()
    },
  }
}

test('savings insights page shows empty state and supports navigation', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Savings User')
  await signIn(page, email, password, name)
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Savings insights' }).click()
  await expect(page.getByRole('heading', { name: 'Savings insights', level: 1 })).toBeVisible()
  await expect(page.getByText(/No savings recommendations/)).toBeVisible()
  await page.goto('/savings-insights')
  await expect(page.getByRole('heading', { name: 'Savings insights', level: 1 })).toBeVisible()
})

test('savings insights generates, reviews and persists history', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Savings Reviewer')
  await signIn(page, email, password, name)
  const client = await apiClient(page, email, password)

  const account = await client.post('/accounts', { name: 'Main', account_type: 'BANK', opening_balance: '10000.00', currency: 'INR' })
  const categories = await client.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  await client.post('/subscriptions', {
    name: 'Streaming',
    account_id: account.id,
    category_id: expense.id,
    amount: '600.00',
    billing_cycle: 'MONTHLY',
    currency: 'INR',
    start_date: monthDate(2, 1),
    next_renewal_date: monthDate(-1, 1),
  })

  const loginRes = await page.request.post(`${api}/auth/login`, {
    headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' },
    data: { email, password },
  })
  const token = (await loginRes.json()).access_token
  const auth = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const gen = await page.request.post(`${api}/savings-recs/generate?currency=INR`, { headers: auth })
  expect(gen.status()).toBe(200)
  const listed = await page.request.get(`${api}/savings-recs?currency=INR`, { headers: auth })
  expect((await listed.json()).total_count).toBeGreaterThan(0)

  await page.goto('/savings-insights')
  await expect(page.getByRole('heading', { name: 'Savings insights', level: 1 })).toBeVisible()
  await expect(page.locator('tbody').first()).toContainText('Review subscription: Streaming')
  await expect(page.getByText(/Estimated monthly savings/)).toBeVisible()
  await expect(page.locator('tbody').first()).toContainText('600.00')
  await page.getByRole('button', { name: 'Refresh insights' }).click()
  await expect(page.getByText('Insights refreshed.')).toBeVisible()
  await page.getByLabel('Priority').selectOption('low')
  await expect(page.getByText(/No savings recommendations/)).toBeVisible()
  await page.getByLabel('Priority').selectOption('high')
  await expect(page.locator('.summary-grid')).toContainText('INR 600.00')

  await page.getByRole('button', { name: 'Acknowledge' }).first().click()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()
  const history = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Review history' }) })
  await expect(history.getByRole('cell', { name: 'Acknowledged' })).toBeVisible()
  await page.getByRole('button', { name: 'Dismiss' }).first().click()
  await expect(page.getByRole('cell', { name: 'Dismissed' }).first()).toBeVisible()
  await expect(history.getByRole('cell', { name: 'Dismissed' })).toBeVisible()
  await page.getByLabel('Review status').selectOption('acknowledged')
  await expect(page.getByText(/No savings recommendations/)).toBeVisible()
  await page.getByLabel('Review status').selectOption('dismissed')
  await expect(page.locator('.summary-grid')).toContainText('INR 0.00')
  await page.getByText('Assumptions', { exact: true }).click()
  await expect(page.locator('details li').first()).toBeVisible()
  await page.getByRole('link', { name: 'View', exact: true }).click()
  await expect(page.getByRole('article', { name: 'Streaming' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Show all subscriptions' })).toBeVisible()
  await page.goBack()

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Review history', level: 2 })).toBeVisible()
  await expect(page.locator('tbody').first()).toContainText('Review subscription: Streaming')
})

test('savings insights are owner-isolated and support mobile/dark review flow', async ({ page }) => {
  const [emailA, passwordA, nameA] = await registerVerified(page, 'Savings A')
  await signIn(page, emailA, passwordA, nameA)
  const clientA = await apiClient(page, emailA, passwordA)
  const account = await clientA.post('/accounts', { name: 'A Main', account_type: 'BANK', opening_balance: '10000.00', currency: 'INR' })
  const categories = await clientA.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  await clientA.post('/subscriptions', { name: 'Owner Stream', account_id: account.id, category_id: expense.id, amount: '700.00', billing_cycle: 'MONTHLY', currency: 'INR', start_date: monthDate(2, 1), next_renewal_date: monthDate(-1, 1) })
  const loginA = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email: emailA, password: passwordA } })
  const tokenA = (await loginA.json()).access_token
  const authA = { Authorization: `Bearer ${tokenA}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const gen1 = await page.request.post(`${api}/savings-recs/generate?currency=INR`, { headers: authA })
  expect(gen1.status()).toBe(200)
  const gen2 = await page.request.post(`${api}/savings-recs/generate?currency=INR`, { headers: authA })
  expect(gen2.status()).toBe(200)
  expect((await gen2.json()).created).toBe(0)
  const listedA = await page.request.get(`${api}/savings-recs?currency=INR`, { headers: authA })
  expect((await listedA.json()).total_count).toBeGreaterThan(0)

  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/savings-insights')
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.getByRole('heading', { name: 'Savings insights', level: 1 })).toBeVisible()
  await expect(page.locator('tbody').first()).toContainText('Owner Stream')
  await page.getByRole('button', { name: 'Acknowledge' }).first().click()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()
  await page.reload()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()

  await page.context().clearCookies()
  await page.goto('/login')
  const [emailB, passwordB, nameB] = await registerVerified(page, 'Savings B')
  await signIn(page, emailB, passwordB, nameB)
  const loginB = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email: emailB, password: passwordB } })
  const tokenB = (await loginB.json()).access_token
  const authB = { Authorization: `Bearer ${tokenB}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const listedB = await page.request.get(`${api}/savings-recs?currency=INR`, { headers: authB })
  expect((await listedB.json()).total_count).toBe(0)
  await page.goto('/savings-insights')
  await expect(page.getByText(/No savings recommendations/)).toBeVisible()
  await expect(page.getByText('Owner Stream')).toHaveCount(0)
})
