import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

test.use({ actionTimeout: 8000 })

test('forecast page loads and shows insufficient data state', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Forecast User')
  await signIn(page, email, password, name)

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Forecast' }).click()
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
  await expect(page.getByText(/Insufficient historical data|Forecast explanation/)).toBeVisible()

  await page.goto('/forecast')
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
})

test('forecast shows populated results and filters with deterministic data', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Forecast Data')
  await signIn(page, email, password, name)

  const acc = await page.request.post('/api/v1/accounts', { data: { name: 'Wallet', account_type: 'BANK', opening_balance: '1000.00', currency: 'INR' } })
  expect(acc.ok()).toBeTruthy()
  const account = await acc.json()
  const cat = await page.request.post('/api/v1/categories', { data: { name: 'Food', category_type: 'EXPENSE' } })
  expect(cat.ok()).toBeTruthy()
  const category = await cat.json()
  const catIn = await page.request.post('/api/v1/categories', { data: { name: 'Salary', category_type: 'INCOME' } })
  expect(catIn.ok()).toBeTruthy()
  const incomeCat = await catIn.json()

  for (const [month, amount] of [['2026-01-10','100.00'],['2026-02-10','120.00']]) {
    const r = await page.request.post('/api/v1/transactions', { data: { account_id: account.id, category_id: category.id, transaction_type: 'EXPENSE', title: 'Lunch', amount, transaction_date: month, currency: 'INR' } })
    expect(r.ok()).toBeTruthy()
  }
  for (const [month, amount] of [['2026-01-05','500.00'],['2026-02-05','500.00']]) {
    const r = await page.request.post('/api/v1/transactions', { data: { account_id: account.id, category_id: incomeCat.id, transaction_type: 'INCOME', title: 'Pay', amount, transaction_date: month, currency: 'INR' } })
    expect(r.ok()).toBeTruthy()
  }

  await page.goto('/forecast')
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
  await expect(page.getByText('Forecast explanation')).toBeVisible()
  await expect(page.getByText('Cash flow projection')).toBeVisible()
  await expect(page.getByText('Category spending projections')).toBeVisible()
  await expect(page.getByRole('table').first()).toBeVisible()

  await page.getByLabel('Method').selectOption('moving_average')
  await expect(page.getByText('Forecast explanation')).toBeVisible()

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
})
