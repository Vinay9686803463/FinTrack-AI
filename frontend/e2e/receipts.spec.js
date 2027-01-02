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
  const search = receiptSection.getByLabel('Search receipts')
  await search.fill('mock mart')
  await expect(receiptSection.getByText('receipt.png')).toBeVisible()
  const status = receiptSection.getByRole('combobox', { name: 'Status', exact: true })
  await status.selectOption('PENDING')
  await expect(receiptSection.getByText('No receipts found.')).toBeVisible()
  await status.selectOption('COMPLETED')
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(receiptSection.getByLabel('Merchant', { exact: true })).toHaveValue('Mock Mart')
  await expect(receiptSection.getByLabel('Receipt number')).toHaveValue('MOCK-001')
  await expect(receiptSection.getByLabel('Total', { exact: true })).toHaveValue('120.00')
  await expect(receiptSection.getByLabel('Item', { exact: true })).toHaveValue('Sample item')
  await receiptSection.getByLabel('Item', { exact: true }).fill('Lunch box')
  await receiptSection.getByRole('button', { name: 'Add line item' }).click()
  await expect(receiptSection.getByLabel('Item', { exact: true })).toHaveCount(2)
  await receiptSection.getByRole('button', { name: 'Remove item' }).last().click()
  await receiptSection.getByLabel('Receipt number').fill('R-289')
  await receiptSection.getByLabel('Notes').fill('Team lunch')
  await receiptSection.getByLabel('Total', { exact: true }).fill('119.99')
  await expect(receiptSection.getByText(/does not match total/)).toBeVisible()
  await receiptSection.getByLabel('Total', { exact: true }).fill('120')
  await expect(receiptSection.getByText(/does not match total/)).toHaveCount(0)
  await receiptSection.getByLabel('Date', { exact: true }).fill('2026-01-02')
  await receiptSection.getByRole('combobox', { name: 'Category', exact: true }).selectOption('Food (EXPENSE)')
  await receiptSection.getByRole('button', { name: 'Save review' }).click()
  await expect(page.getByText('Receipt review saved.')).toBeVisible()

  // Receipt is attached to an existing transaction; confirm-create is not applicable.
  await expect(receiptSection.getByText(/Linked transaction/)).toBeVisible()
  await page.reload()
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(receiptSection.getByLabel('Date', { exact: true })).toHaveValue('2026-01-02')
  await expect(receiptSection.getByLabel('Receipt number')).toHaveValue('R-289')
  await expect(receiptSection.getByLabel('Item', { exact: true })).toHaveValue('Lunch box')
  await expect(receiptSection.getByLabel('Notes')).toHaveValue('Team lunch')
  await expect(receiptSection.getByRole('button', { name: 'Transaction created' })).toBeDisabled()
})
