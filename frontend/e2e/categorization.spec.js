import { expect, test } from '@playwright/test'
import { login, register, uniqueEmail } from './helpers'

test('categorization suggests and applies merchant preference', async ({ page }) => {
  const email = uniqueEmail('cat')
  await register(page, { email })
  await login(page, { email })
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Categories' }).click()

  await page.getByLabel('Name').fill('Transport')
  await page.getByLabel('Type').selectOption('EXPENSE')
  await page.getByRole('button', { name: 'Create category' }).click()
  await expect(page.getByText('Category created.')).toBeVisible()

  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Accounts' }).click()
  await page.getByLabel('Account name').fill('Wallet')
  await page.getByLabel('Account type').selectOption('CASH')
  await page.getByLabel('Opening balance').fill('1000')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Account created.')).toBeVisible()

  await page.getByRole('link', { name: 'Transactions' }).click()
  await page.getByRole('button', { name: 'Add transaction' }).click()
  await page.getByLabel('Title').fill('Cab ride')
  await page.getByLabel('Amount').fill('120')
  await page.getByLabel('Merchant').fill('Uber')
  await page.getByLabel('Description').fill('office ride')
  await page.getByRole('button', { name: 'Suggest category' }).click()
  await expect(page.getByText(/Suggested: .*Transport/)).toBeVisible()
  await expect(page.getByText(/confidence|medium|rule/i)).toBeVisible()
  await page.getByRole('button', { name: 'Apply suggestion' }).click()
  await expect(page.getByLabel('Category')).toHaveValue(/.+/)
  await page.getByLabel('Remember this merchant preference').check()
  await page.getByRole('button', { name: 'Save transaction' }).click()
  await expect(page.getByText('Transaction saved.')).toBeVisible()
})
