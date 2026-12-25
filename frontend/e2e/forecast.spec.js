import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

test.use({ actionTimeout: 8000 })

test('forecast page loads and shows insufficient data state', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Forecast User')
  await signIn(page, email, password, name)
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Forecast' }).click()
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
  await expect(page.getByText(/Insufficient historical data/)).toBeVisible()
  await page.goto('/forecast')
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
})

test('forecast page shows filters and reloads', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Forecast Filters')
  await signIn(page, email, password, name)
  await page.goto('/forecast')
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
  await expect(page.getByLabel('Currency')).toBeVisible()
  await expect(page.getByLabel('Months')).toBeVisible()
  await expect(page.getByLabel('Method')).toBeVisible()
  await expect(page.getByLabel('Account')).toBeVisible()
  await expect(page.getByLabel('Category')).toBeVisible()
  await page.getByLabel('Method').selectOption('moving_average')
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Forecasting', level: 1 })).toBeVisible()
})
