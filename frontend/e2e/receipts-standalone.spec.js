import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

test.use({ actionTimeout: 8000 })

test('standalone receipt upload review confirm creates one transaction', async ({ page }) => {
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

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Receipts' }).click()
  await expect(page.getByRole('heading', { name: 'Receipts', level: 1 })).toBeVisible()
  const receiptSection = page.getByRole('region', { name: 'Receipts' })
  await receiptSection.getByLabel('Choose file').setInputFiles({
    name: 'receipt.png',
    mimeType: 'image/png',
    buffer: Buffer.from('89504e470d0a1a0a0000000d494844520000000a0000000a0802000000025058ea0000001549444154789c63fcffff3f036ec084476e044b0300a5e303117d92a66a0000000049454e44ae426082', 'hex'),
  })
  await expect(page.getByText('Receipt uploaded.')).toBeVisible()

  await receiptSection.getByRole('button', { name: 'Extract receipt', exact: true }).click()
  await expect(page.getByText('Receipt extraction completed.')).toBeVisible()
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await receiptSection.getByLabel('Merchant', { exact: true }).fill('Grocery market')
  await receiptSection.getByRole('button', { name: 'Suggest category' }).click()
  const category = receiptSection.getByRole('combobox', { name: 'Category', exact: true })
  await expect(category.locator('option:checked')).toHaveText('Groceries (EXPENSE)')
  await receiptSection.getByLabel('Total', { exact: true }).fill('120')
  await receiptSection.getByLabel('Date', { exact: true }).fill('2026-01-02')
  await receiptSection.getByLabel('Title', { exact: true }).fill('Receipt lunch')
  await receiptSection.getByRole('combobox', { name: 'Account', exact: true }).selectOption({ label: 'Wallet (INR)' })
  await receiptSection.getByRole('combobox', { name: 'Category', exact: true }).selectOption({ label: 'Food (EXPENSE)' })
  await category.selectOption({ label: 'Groceries (EXPENSE)' })

  await receiptSection.getByRole('button', { name: 'Save review' }).click()
  await expect(page.getByText('Receipt review saved.')).toBeVisible()
  await expect(receiptSection.getByRole('button', { name: 'Create transaction', exact: true })).toBeVisible()

  await page.reload()
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(receiptSection.getByLabel('Title', { exact: true })).toHaveValue('Receipt lunch')
  await expect(category.locator('option:checked')).toHaveText('Groceries (EXPENSE)')
  await expect(receiptSection.getByRole('combobox', { name: 'Account' }).locator('option:checked')).toHaveText('Wallet (INR)')
  await receiptSection.getByLabel('Notes').fill('Final review edit')
  await receiptSection.getByLabel('Item', { exact: true }).fill('Lunch')
  page.once('dialog', d => d.accept())
  await receiptSection.getByRole('button', { name: 'Create transaction', exact: true }).click()
  await expect(page.getByText('Transaction created from receipt.')).toBeVisible()
  await expect(receiptSection.getByRole('button', { name: 'Transaction created' })).toBeDisabled()
  await receiptSection.getByText(/Linked transaction/).getByRole('link').click()
  await expect(page.getByRole('heading', { name: 'Transaction details' })).toBeVisible()
  await expect(page.getByText('Groceries', { exact: true })).toBeVisible()
  await expect(page.getByText('Receipt lunch', { exact: true })).toBeVisible()
  await expect(page.getByText(/Final review edit/)).toBeVisible()
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(receiptSection.getByLabel('Item', { exact: true })).toHaveValue('Lunch')
  await page.goBack()
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(receiptSection.getByText(/Linked transaction/)).toBeVisible()

  await page.reload()
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Receipts' }).click()
  await receiptSection.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(receiptSection.getByRole('button', { name: 'Transaction created' })).toBeDisabled()
  await expect(receiptSection.getByLabel('Notes')).toHaveValue('Final review edit')
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('table', { name: 'Account balances' })).toContainText('₹4,880.00')
})
