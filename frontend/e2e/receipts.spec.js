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

  await page.getByRole('link', { name: 'Lunch' }).click()
  await expect(page.getByRole('heading', { name: 'Transaction details' })).toBeVisible()
  const receiptSection = page.getByRole('region', { name: 'Receipts' })
  await expect(receiptSection).toBeVisible()
  await receiptSection.getByLabel('Choose file').setInputFiles({
    name: 'receipt.png',
    mimeType: 'image/png',
    buffer: Buffer.from('89504e470d0a1a0a0000000d494844520000000a0000000a0802000000025058ea0000001549444154789c63fcffff3f036ec084476e044b0300a5e303117d92a66a0000000049454e44ae426082', 'hex'),
  })
  await expect(page.getByText('Receipt uploaded.')).toBeVisible()

  await receiptSection.getByRole('button', { name: 'Extract receipt', exact: true }).click()
  await expect(page.getByText('Receipt extraction completed.')).toBeVisible()
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await receiptSection.getByLabel('Total', { exact: true }).fill('120')
  await receiptSection.getByLabel('Date', { exact: true }).fill('2026-01-02')
  await receiptSection.getByRole('combobox', { name: 'Category', exact: true }).selectOption('Food (EXPENSE)')
  await receiptSection.getByRole('button', { name: 'Save review' }).click()
  await expect(page.getByText('Receipt review saved.')).toBeVisible()

  page.once('dialog', d => d.accept())
  await receiptSection.getByRole('button', { name: 'Create transaction' }).click()
  await expect(page.getByText('Transaction created from receipt.')).toBeVisible()
})
