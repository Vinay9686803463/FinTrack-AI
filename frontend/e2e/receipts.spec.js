import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

test.use({ actionTimeout: 8000 })

test('receipt upload extract review and explicit confirm', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Receipt User')
  await signIn(page, email, password, name)

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Categories' }).click()
  await page.getByLabel('Name').fill('Food')
  await page.getByRole('button', { name: 'Create category' }).click()
  await expect(page.getByText('Category created.')).toBeVisible()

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
  await form.getByLabel('Title').fill('Lunch')
  await form.getByLabel('Amount').fill('120')
  await form.getByLabel('Account').selectOption({ label: 'Wallet (INR)' })
  await form.getByLabel('Category').selectOption({ label: 'Food' })
  await form.getByRole('button', { name: 'Save transaction' }).click()
  await expect(page.getByText('Transaction saved.')).toBeVisible({ timeout: 10000 })

  await page.getByRole('button', { name: 'Details' }).first().click()
  const receiptSection = page.getByRole('region', { name: 'Receipts' })
  await expect(receiptSection).toBeVisible()
  await receiptSection.getByLabel('Choose file').setInputFiles({
    name: 'receipt.png',
    mimeType: 'image/png',
    buffer: Buffer.from('89504e470d0a1a0a' + '00'.repeat(200), 'hex'),
  })
  await expect(page.getByText('Receipt uploaded.')).toBeVisible()

  await receiptSection.getByRole('button', { name: 'Extract receipt' }).click()
  await expect(page.getByText('Receipt extraction completed.')).toBeVisible()
  await receiptSection.getByRole('button', { name: 'Review' }).click()
  await receiptSection.getByLabel('Total').fill('120')
  await receiptSection.getByLabel('Date').fill('2026-01-02')
  await receiptSection.getByLabel('Account').selectOption({ label: /Wallet/ })
  await receiptSection.getByLabel('Category').selectOption({ label: /Food/ })
  await receiptSection.getByRole('button', { name: 'Save review' }).click()
  await expect(page.getByText('Receipt review saved.')).toBeVisible()

  page.once('dialog', d => d.accept())
  await receiptSection.getByRole('button', { name: 'Create transaction' }).click()
  await expect(page.getByText('Transaction created from receipt.')).toBeVisible()
})
