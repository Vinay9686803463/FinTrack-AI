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

  const loginRes = await page.request.post(`${api}/auth/login`, {
    headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' },
    data: { email, password },
  })
  const token = (await loginRes.json()).access_token
  const auth = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const gen = await page.request.post(`${api}/anomaly/generate?currency=INR`, { headers: auth })
  expect(gen.status()).toBe(200)
  const listed = await page.request.get(`${api}/anomaly/user?currency=INR`, { headers: auth })
  const body = await listed.json()
  expect(body.total_count, JSON.stringify(body)).toBeGreaterThan(0)

  await page.goto('/anomalies')
  await expect(page.getByRole('heading', { name: 'Unusual spending', level: 1 })).toBeVisible()
  await expect(page.getByRole('cell', { name: /Unusually large expense: Laptop spike/ }).first()).toBeVisible()
  await expect(page.locator('tbody').first()).toContainText('historical average')
  await page.getByRole('button', { name: 'Refresh signals' }).click()
  await expect(page.getByText('Signals refreshed.')).toBeVisible()
  await page.getByLabel('Currency', { exact: true }).fill('us')
  await expect(page.getByRole('button', { name: 'Refresh signals' })).toBeDisabled()
  await page.getByLabel('Currency', { exact: true }).fill('usd')
  await expect(page.getByText(/No unusual spending signals/)).toBeVisible()
  await page.getByLabel('Currency', { exact: true }).fill('inr')

  await page.getByRole('combobox', { name: 'Severity', exact: true }).selectOption('low')
  await expect(page.getByText(/No unusual spending signals/)).toBeVisible()
  await page.getByRole('combobox', { name: 'Severity', exact: true }).selectOption('high')
  await expect(page.getByRole('cell', { name: /Unusually large expense: Laptop spike/ }).first()).toBeVisible()

  await page.getByRole('button', { name: 'Acknowledge' }).first().click()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Dismiss' }).first().click()
  await expect(page.getByRole('cell', { name: 'Dismissed' }).first()).toBeVisible()
  await page.getByLabel('Review status').selectOption('acknowledged')
  await expect(page.getByText(/No unusual spending signals/)).toBeVisible()
  await page.getByLabel('Review status').selectOption('dismissed')
  await page.getByRole('link', { name: 'View', exact: true }).first().click()
  await expect(page).toHaveURL(/\/transactions\/[0-9a-f-]+$/)
  await expect(page.getByRole('heading', { name: 'Transaction details' })).toBeVisible()
  await expect(page.getByText('Laptop spike', { exact: true })).toBeVisible()
  await page.goBack()

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Review history', level: 2 })).toBeVisible()
  await expect(page.getByRole('cell', { name: /Unusually large expense: Laptop spike/ }).first()).toBeVisible()
})

test('anomalies are owner-isolated and support mobile/dark review flow', async ({ page }) => {
  const [emailA, passwordA, nameA] = await registerVerified(page, 'Anomaly A')
  await signIn(page, emailA, passwordA, nameA)
  const clientA = await apiClient(page, emailA, passwordA)
  const account = await clientA.post('/accounts', { name: 'A Main', account_type: 'BANK', opening_balance: '50000.00', currency: 'INR' })
  const categories = await clientA.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  for (const days of [180, 150, 120, 90, 60, 30]) {
    await clientA.post('/transactions', { account_id: account.id, category_id: expense.id, transaction_type: 'EXPENSE', title: 'Regular', amount: '100.00', transaction_date: daysAgo(days) })
  }
  await clientA.post('/transactions', { account_id: account.id, category_id: expense.id, transaction_type: 'EXPENSE', title: 'Owner spike', amount: '9000.00', transaction_date: daysAgo(2) })
  const loginA = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email: emailA, password: passwordA } })
  const tokenA = (await loginA.json()).access_token
  const authA = { Authorization: `Bearer ${tokenA}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const genA1 = await page.request.post(`${api}/anomaly/generate?currency=INR`, { headers: authA })
  expect(genA1.status()).toBe(200)
  const genA2 = await page.request.post(`${api}/anomaly/generate?currency=INR`, { headers: authA })
  expect(genA2.status()).toBe(200)
  expect((await genA2.json()).created).toBe(0)
  const listedA = await page.request.get(`${api}/anomaly/user?currency=INR`, { headers: authA })
  const bodyA = await listedA.json()
  expect(bodyA.total_count).toBeGreaterThan(0)

  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/anomalies')
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.getByRole('heading', { name: 'Unusual spending', level: 1 })).toBeVisible()
  await expect(page.locator('tbody').first()).toContainText('Owner spike')
  await page.getByRole('button', { name: 'Acknowledge' }).first().click()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()
  await page.reload()
  await expect(page.getByRole('cell', { name: 'Acknowledged' }).first()).toBeVisible()

  await page.context().clearCookies()
  await page.goto('/login')
  const [emailB, passwordB, nameB] = await registerVerified(page, 'Anomaly B')
  await signIn(page, emailB, passwordB, nameB)
  const loginB = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email: emailB, password: passwordB } })
  const tokenB = (await loginB.json()).access_token
  const authB = { Authorization: `Bearer ${tokenB}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const listedB = await page.request.get(`${api}/anomaly/user?currency=INR`, { headers: authB })
  expect((await listedB.json()).total_count).toBe(0)
  await page.goto('/anomalies')
  await expect(page.getByText(/No unusual spending signals/)).toBeVisible()
  await expect(page.getByText('Owner spike')).toHaveCount(0)
})
