import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

test.use({ actionTimeout: 8000 })

test('categorization suggestions, preferences and bulk preview', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Category User')
  await signIn(page, email, password, name)

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Categories' }).click()
  await expect(page.getByRole('heading', { name: 'Categories', level: 1 })).toBeVisible()
  await page.getByLabel('Name').fill('Transport')
  await page.getByRole('button', { name: 'Create category' }).click()
  await expect(page.getByText('Category created.').last()).toBeVisible()
  await page.getByLabel('Name').fill('Shopping')
  await page.getByRole('button', { name: 'Create category' }).click()
  await expect(page.getByText('Category created.').last()).toBeVisible()

  await page.getByRole('link', { name: 'Accounts' }).click()
  await page.getByRole('button', { name: 'Add account' }).click()
  await page.getByLabel('Name').fill('Wallet')
  await page.getByLabel('Type').selectOption('CASH')
  await page.getByLabel('Opening balance').fill('5000')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Account created.')).toBeVisible()

  await page.getByRole('link', { name: 'Transactions' }).click()
  await page.getByRole('button', { name: 'Add transaction' }).click()
  const form = page.getByRole('region', { name: 'New transaction' })
  await form.getByLabel('Title').fill('Cab ride')
  await form.getByLabel('Amount').fill('120')
  await form.getByLabel('Merchant').fill('Uber')
  await form.getByLabel('Description').fill('office ride')
  await form.getByRole('button', { name: 'Suggest category' }).click()
  const suggestion = form.locator('p', { hasText: 'Suggested:' })
  await expect(suggestion).toContainText('Transport')
  await expect(suggestion).toContainText(/medium|high|low/i)
  await form.getByRole('button', { name: 'Apply suggestion' }).click()
  await expect(form.getByLabel('Category')).not.toHaveValue('')
  await form.getByLabel('Remember this merchant preference').check()
  await form.getByRole('button', { name: 'Save transaction' }).click()
  await expect(page.getByText('Transaction saved.').last()).toBeVisible()

  // Reuse saved merchant preference on a new transaction; dismiss and manual override
  await page.getByRole('button', { name: 'Add transaction' }).click()
  const form2 = page.getByRole('region', { name: 'New transaction' })
  await form2.getByLabel('Title').fill('Another cab')
  await form2.getByLabel('Amount').fill('80')
  await form2.getByLabel('Merchant').fill('Uber')
  await form2.getByRole('button', { name: 'Suggest category' }).click()
  const suggestion2 = form2.locator('p', { hasText: 'Suggested:' })
  await expect(suggestion2).toBeVisible()
  await expect(suggestion2).toContainText(/preference/i)
  await form2.getByRole('button', { name: 'Dismiss' }).click()
  await expect(form2.getByText(/Suggested:/)).not.toBeVisible()
  await form2.getByLabel('Category').selectOption({ label: 'Shopping' })
  await form2.getByRole('button', { name: 'Save transaction' }).click()
  await expect(page.getByText('Transaction saved.').last()).toBeVisible()

  // Bulk categorization preview + explicit confirm
  await page.getByLabel('Select Cab ride').check()
  const bulk = page.locator('div.panel', { has: page.getByRole('heading', { name: 'Bulk categorization' }) })
  await expect(bulk).toBeVisible()
  await bulk.getByRole('button', { name: 'Preview suggestions' }).click()
  await expect(bulk.getByText(/Transport/).first()).toBeVisible()
  // A preview is consent for exactly the selected rows, even when the count stays the same.
  await page.getByLabel('Select Another cab').check()
  await page.getByLabel('Select Cab ride').uncheck()
  await expect(bulk.getByRole('button', { name: /Apply .* suggestion/ })).toHaveCount(0)
  await bulk.getByRole('button', { name: 'Preview suggestions' }).click()
  await expect(bulk.getByText(/Transport/).first()).toBeVisible()
  page.once('dialog', (d) => d.accept())
  await bulk.getByRole('button', { name: /Apply .* suggestion/ }).click()
  await expect(page.getByText('Suggestions applied.')).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'Another cab' })).toContainText('Transport')

  // Merchant preference management
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Categories' }).click()
  await expect(page.getByRole('heading', { name: 'Merchant preferences' })).toBeVisible()
  await expect(page.getByText('uber')).toBeVisible()
  await page.getByRole('button', { name: 'Remove' }).first().click()
  await expect(page.getByText('Preference removed.')).toBeVisible()

  // Mobile responsiveness
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByRole('heading', { name: 'Merchant preferences' })).toBeVisible()
})
