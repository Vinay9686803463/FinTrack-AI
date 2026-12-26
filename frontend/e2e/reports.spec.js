import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
test.use({ actionTimeout: 8000 })

async function apiClient(page, email, password) {
  const res = await page.request.post(`${api}/auth/login`, {
    headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' },
    data: { email, password },
  })
  expect(res.status()).toBe(200)
  const token = (await res.json()).access_token
  const headers = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  return {
    async post(path, data) {
      const response = await page.request.post(`${api}${path}`, { headers, data })
      expect(response.status(), `${path}: ${await response.text()}`).toBe(201)
      return response.json()
    },
    async get(path) {
      const response = await page.request.get(`${api}${path}`, { headers })
      expect(response.status(), `${path}: ${await response.text()}`).toBe(200)
      return response.json()
    },
  }
}

test('reports preview loads and exports download', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Report User')
  await signIn(page, email, password, name)
  const client = await apiClient(page, email, password)

  const account = await client.post('/accounts', { name: 'Main', account_type: 'BANK', opening_balance: '5000.00', currency: 'INR' })
  const categories = await client.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  await client.post('/transactions', { account_id: account.id, category_id: expense.id, transaction_type: 'EXPENSE', title: 'Report lunch', amount: '123.45', transaction_date: '2026-01-10' })

  await page.goto('/reports')
  await expect(page.getByRole('heading', { name: 'Financial reports', level: 1 })).toBeVisible()
  await page.getByLabel('Report month').fill('2026-01')
  await expect(page.getByRole('heading', { name: 'Preview' })).toBeVisible()
  await expect(page.getByText('Report lunch').first()).toBeVisible({ timeout: 15000 })
  await expect(page.getByText(/123\.45/).first()).toBeVisible()

  const [pdfDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Download PDF' }).click(),
  ])
  expect((await pdfDownload.suggestedFilename())).toMatch(/\.pdf$/)

  await page.goto('/exports')
  await expect(page.getByRole('heading', { name: 'Export data', level: 1 })).toBeVisible()
  const [csvDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Download CSV' }).click(),
  ])
  expect((await csvDownload.suggestedFilename())).toMatch(/\.csv$/)

  const [xlsxDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Download XLSX' }).click(),
  ])
  expect((await xlsxDownload.suggestedFilename())).toMatch(/\.xlsx$/)
})
