import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
test.use({ actionTimeout: 8000 })

function monthDate(monthsBack, day = 10) {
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
  const headers = {
    Authorization: `Bearer ${token}`,
    Origin: 'http://127.0.0.1:5184',
    'X-FinTrack-CSRF': '1',
  }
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

test('forecast page loads and shows insufficient data state', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Forecast User')
  await signIn(page, email, password, name)

  await page
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Forecast' })
    .click()
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
  await expect(page.getByText(/Insufficient historical data/)).toBeVisible()

  await page.goto('/forecast')
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
})

test('forecast renders populated charts, filters and accessible projection tables', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Forecast Planner')
  await signIn(page, email, password, name)
  const client = await apiClient(page, email, password)

  const bank = await client.post('/accounts', {
    name: 'Forecast Bank',
    account_type: 'BANK',
    opening_balance: '1000.00',
    currency: 'INR',
  })
  const cash = await client.post('/accounts', {
    name: 'Forecast Wallet',
    account_type: 'WALLET',
    opening_balance: '500.00',
    currency: 'INR',
  })
  const categories = await client.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  const income = categories.find((c) => c.category_type === 'INCOME')
  expect(expense).toBeTruthy()
  expect(income).toBeTruthy()

  for (const [index, amount] of ['300.00', '200.00', '100.00'].entries()) {
    const when = monthDate(3 - index)
    await client.post('/transactions', {
      account_id: bank.id,
      category_id: income.id,
      transaction_type: 'INCOME',
      title: `Salary ${when}`,
      amount: '500.00',
      transaction_date: when,
    })
    await client.post('/transactions', {
      account_id: bank.id,
      category_id: expense.id,
      transaction_type: 'EXPENSE',
      title: `Rent ${when}`,
      amount,
      transaction_date: when,
    })
    await client.post('/transactions', {
      account_id: cash.id,
      category_id: expense.id,
      transaction_type: 'EXPENSE',
      title: `Coffee ${when}`,
      amount: '40.00',
      transaction_date: when,
    })
  }
  const now = new Date()
  const monthStart = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1))
    .toISOString()
    .slice(0, 10)
  const monthEnd = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 0))
    .toISOString()
    .slice(0, 10)
  await client.post('/budgets', {
    name: 'Forecast Budget',
    category_id: expense.id,
    amount: '500.00',
    currency: 'INR',
    period_type: 'MONTHLY',
    start_date: monthStart,
    end_date: monthEnd,
  })
  await client.post('/goals', { title: 'Forecast Goal', target_amount: '5000.00', currency: 'INR' })
  await client.post('/recurring', {
    title: 'Forecast Subscription',
    transaction_type: 'EXPENSE',
    account_id: bank.id,
    category_id: expense.id,
    amount: '120.00',
    frequency: 'MONTHLY',
    currency: 'INR',
    start_date: monthDate(2, 1),
  })

  await page.goto('/forecast')
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
  await expect(page.getByRole('status')).toHaveCount(0)
  const monthsResponse = page.waitForResponse(
    (r) => r.url().includes('/forecast/summary') && r.url().includes('months=3'),
  )
  await page.getByRole('combobox', { name: 'Months', exact: true }).selectOption('3')
  const initial = await (await monthsResponse).json()
  expect(initial.months).toBe(3)

  await expect(page.locator('svg.recharts-surface').first()).toBeVisible()
  expect(await page.locator('.recharts-line').count()).toBeGreaterThanOrEqual(4)

  const panel = (title) =>
    page.locator('.panel').filter({ has: page.getByRole('heading', { name: title, level: 2 }) })
  await expect(panel('Cash flow projection').getByRole('table')).toBeVisible()
  await expect(panel('Cash flow projection').getByRole('table').locator('tbody tr')).toHaveCount(3)
  await expect(panel('Cash flow projection').getByRole('columnheader')).toHaveText([
    'Month',
    'Income',
    'Expenses',
    'Net',
    'Projected balance',
  ])
  await expect(panel('Forecast explanation')).toContainText('Backtest')
  await expect(panel('Category spending projections').getByRole('table')).toBeVisible()
  await expect(panel('Budget utilization projections').getByRole('table')).toContainText(
    'Forecast Budget',
  )
  await expect(panel('Recurring impact').getByRole('table')).toContainText('Forecast Subscription')
  await expect(panel('Savings goal projections').getByRole('table')).toContainText('Forecast Goal')
  await page.setViewportSize({ width: 360, height: 800 })
  await expect(panel('Cash flow projection').locator('thead')).toHaveCSS('position', 'static')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.setViewportSize({ width: 1280, height: 800 })

  const cashflowResponse = page.waitForResponse(
    (r) => r.url().includes('/forecast/summary') && r.url().includes('account_id='),
  )
  await page.getByRole('combobox', { name: 'Account', exact: true }).selectOption({ label: 'Forecast Wallet' })
  const filtered = await (await cashflowResponse).json()
  expect(filtered.filters.account_id).toBe(cash.id)
  await expect(panel('Cash flow projection').getByRole('table').locator('tbody tr')).toHaveCount(3)
  await expect(panel('Cash flow projection').getByRole('table')).toContainText('40.00')

  const categoryResponse = page.waitForResponse(
    (r) => r.url().includes('/forecast/summary') && r.url().includes('category_id='),
  )
  await page.getByRole('combobox', { name: 'Category', exact: true }).selectOption({ label: expense.name })
  const catFiltered = await (await categoryResponse).json()
  expect(catFiltered.filters.category_id).toBe(expense.id)

  const methodResponse = page.waitForResponse(
    (r) => r.url().includes('/forecast/summary') && r.url().includes('method=trend'),
  )
  await page.getByRole('combobox', { name: 'Method', exact: true }).selectOption('trend')
  const trend = await (await methodResponse).json()
  expect(trend.method).toBe('trend')
  await expect(panel('Forecast explanation')).toContainText('trend')
})
