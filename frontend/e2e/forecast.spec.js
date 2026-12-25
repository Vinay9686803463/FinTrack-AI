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
