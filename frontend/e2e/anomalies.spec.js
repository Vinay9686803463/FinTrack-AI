import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
test.use({ actionTimeout: 8000 })

function daysAgo(days) {
  const d = new Date()
  d.setUTCDate(d.getUTCDate() - days)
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

test('anomalies page shows empty state and supports navigation', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Anomaly User')
  await signIn(page, email, password, name)
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Unusual spending' }).click()
  await expect(page.getByRole('heading', { name: 'Unusual spending', level: 1 })).toBeVisible()
  await expect(page.getByText(/No unusual spending signals/)).toBeVisible()
  await page.goto('/anomalies')
  await expect(page.getByRole('heading', { name: 'Unusual spending', level: 1 })).toBeVisible()
})

test('anomalies detects, filters, acknowledges and persists review history', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Anomaly Reviewer')
  await signIn(page, email, password, name)
  const client = await apiClient(page, email, password)

  const account = await client.post('/accounts', { name: 'Main', account_type: 'BANK', opening_balance: '50000.00', currency: 'INR' })
  const categories = await client.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  for (const days of [180, 150, 120, 90, 60, 30]) {
    await client.post('/transactions', { account_id: account.id, category_id: expense.id, transaction_type: 'EXPENSE', title: 'Regular', amount: '100.00', transaction_date: daysAgo(days) })
  }
  await client.post('/transactions', { account_id: account.id, category_id: expense.id, transaction_type: 'EXPENSE', title: 'Laptop spike', amount: '9000.00', transaction_date: daysAgo(2) })

  const gen = await page.request.post(`${api}/anomaly/generate?currency=INR`, { headers: { Authorization: `Bearer ${(await (await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email, password } })).json()).access_token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' } })
  expect(gen.status()).toBe(200)
  const listed = await page.request.get(`${api}/anomaly/user?currency=INR`, { headers: { Authorization: `Bearer ${(await (await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email, password } })).json()).access_token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' } })
  const body = await listed.json()
  expect(body.total_count, JSON.stringify(body)).toBeGreaterThan(0)

  await page.goto('/anomalies')
  await expect(page.getByRole('heading', { name: 'Unusual spending', level: 1 })).toBeVisible()
  await expect(page.getByText('Unusually large expense: Laptop spike')).toBeVisible()
  await expect(page.getByText(/historical average/i)).toBeVisible()

  await page.getByLabel('Severity', { exact: true }).selectOption('low')
  await expect(page.getByText(/No unusual spending signals/)).toBeVisible()
  await page.getByLabel('Severity', { exact: true }).selectOption('high')
  await expect(page.getByText('Unusually large expense: Laptop spike')).toBeVisible()

  await page.getByRole('button', { name: 'Acknowledge' }).first().click()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Dismiss' }).first().click()
  await expect(page.getByRole('cell', { name: 'Dismissed' }).first()).toBeVisible()

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Unusual spending', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Review history', level: 2 })).toBeVisible()
  await expect(page.getByText('Unusually large expense: Laptop spike').first()).toBeVisible()
})
