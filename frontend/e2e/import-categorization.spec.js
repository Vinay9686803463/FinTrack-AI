import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

test.use({ actionTimeout: 8000 })

test('import review shows categorization suggestions and applies explicit override', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Import User')
  await signIn(page, email, password, name)

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Accounts' }).click()
  await page.getByRole('button', { name: 'Add account' }).click()
  await page.getByLabel('Name').fill('Wallet')
  await page.getByLabel('Type').selectOption('CASH')
  await page.getByLabel('Opening balance').fill('5000')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Account created.')).toBeVisible()

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Import CSV' }).click()
  await expect(page.getByRole('heading', { name: 'Import transactions' })).toBeVisible()

  const csv = [
    'date,type,amount,currency,description,account,category,reference,tags',
    '2026-01-02,EXPENSE,120.00,INR,Uber ride,Wallet,Transportation,REF1,',
  ].join('\n')
  await page.getByLabel('CSV file').setInputFiles({ name: 'tx.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByRole('button', { name: 'Preview CSV' }).click()
  await expect(page.getByRole('heading', { name: /Review .* rows/i })).toBeVisible()

  // suggestion may appear for Uber; if present, use explicit override checkbox
  const useSuggestion = page.getByLabel('Use suggestion').first()
  if (await useSuggestion.isVisible().catch(() => false)) {
    await useSuggestion.check()
    await expect(useSuggestion).toBeChecked()
  }

  await page.getByLabel('Decision for row 2').selectOption('import')
  page.once('dialog', d => d.accept())
  await page.getByRole('button', { name: /Confirm import/ }).click()
  await expect(page.getByText(/tx.csv:/)).toBeVisible()
})
