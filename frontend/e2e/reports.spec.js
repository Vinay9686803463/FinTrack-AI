import { readFileSync } from 'node:fs'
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

async function save(page, format, filename) {
  const pending = page.waitForEvent('download')
  await page.getByRole('button',{name:'Download '+format}).click()
  const file = await pending
  expect(file.suggestedFilename()).toBe(filename)
  const bytes = readFileSync(await file.path())
  await file.delete()
  return bytes
}

test('private reports, populated category filter and real downloads',async ({page,browser})=>{
  await page.goto('/reports')
  await expect(page).toHaveURL(/\/login/)
  const [email,password,name]=await registerVerified(page,'Report Reader')
  await signIn(page,email,password,name)
  const client=await apiClient(page,email,password)
  const account=await client.post('/accounts',{name:'Report bank',account_type:'BANK',opening_balance:'500.00',currency:'INR'})
  const category=(await client.get('/categories')).find(c=>c.category_type==='EXPENSE')
  const day=new Date()
  day.setUTCDate(1)
  day.setUTCMonth(day.getUTCMonth()-1)
  const date=day.toISOString().slice(0,10)
  await client.post('/transactions',{account_id:account.id,category_id:category.id,transaction_type:'EXPENSE',amount:'42.75',title:'Private report lunch',transaction_date:date})
  await page.goto('/reports')
  await page.getByLabel('Report month').fill(date.slice(0,7))
  await page.getByRole('combobox',{name:'Account'}).selectOption(account.id)
  await page.getByRole('combobox',{name:'Category'}).selectOption(category.id)
  await expect(page.getByRole('table',{name:/Expenses by category/}).getByText('42.75')).toBeVisible()
  await expect(page.getByRole('cell',{name:'Private report lunch'})).toBeVisible()
  expect((await save(page,'PDF','fintrack-monthly.pdf')).subarray(0,5).toString()).toBe('%PDF-')
  await page.goto('/exports')
  expect((await save(page,'CSV','fintrack-transactions.csv')).toString()).toContain('Private report lunch')
  const book=await save(page,'XLSX','fintrack-transactions.xlsx')
  expect(book.subarray(0,2).toString()).toBe('PK')
  expect(book.includes(Buffer.from('xl/worksheets/sheet1.xml'))).toBe(true)
  const other=await browser.newPage({baseURL:'http://127.0.0.1:5184',viewport:{width:390,height:844}})
  try {
    await signIn(other,...await registerVerified(other,'Second Reader'))
    await other.goto('/reports')
    await other.getByLabel('Report month').fill(date.slice(0,7))
    const ledger=other.getByRole('table',{name:/Report preview transactions/})
    await expect(ledger).toContainText('No records')
    await expect(ledger).not.toContainText('Private report lunch')
    expect(await other.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
  } finally { await other.close() }
})
