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

test('savings insights generates, filters, acknowledges and persists review history', async ({ page }) => {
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

  const loginRes = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email, password } })
  const token = (await loginRes.json()).access_token
  const auth = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const gen = await page.request.post(`${api}/savings-recs/generate?currency=INR`, { headers: auth })
  expect(gen.status()).toBe(200)
  const listed = await page.request.get(`${api}/savings-recs?currency=INR`, { headers: auth })
  const body = await listed.json()
  expect(body.total_count).toBeGreaterThan(0)

  await page.goto('/savings-insights')
  await expect(page.getByRole('heading', { name: 'Savings insights', level: 1 })).toBeVisible()
  await expect(page.getByRole('table').first().getByText('Review subscription: Streaming')).toBeVisible()
  await expect(page.getByText(/billing-cycle/i).first()).toBeVisible()

  await page.getByLabel('Priority', { exact: true }).selectOption('low')
  await expect(page.getByText(/No savings recommendations/)).toBeVisible()
  await page.getByLabel('Priority', { exact: true }).selectOption('high')
  await expect(page.getByRole('table').first().getByText('Review subscription: Streaming')).toBeVisible()

  await page.getByRole('button', { name: 'Acknowledge' }).first().click()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Dismiss' }).first().click()
  await expect(page.getByRole('cell', { name: 'Dismissed' }).first()).toBeVisible()

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Review history', level: 2 })).toBeVisible()
  await expect(page.getByRole('table').first().getByText('Review subscription: Streaming')).toBeVisible()
})
