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
  const button = page.getByRole('button', { name: `Download ${format}` })
  await expect(button).toBeEnabled()
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    button.click(),
  ])
  expect(file.suggestedFilename()).toBe(filename)
  const bytes = readFileSync(await file.path())
  await file.delete()
  return bytes
}

for (const reports of [
  ['monthly', 'annual', 'custom', 'statement', 'income', 'expenses', 'categories', 'accounts'],
  ['transactions', 'cashflow', 'budgets', 'goals', 'forecast', 'anomalies', 'savings', 'commitments'],
]) {
  test(`report previews and PDF files from ${reports[0]} through ${reports.at(-1)}`, async ({ page }) => {
    const credentials = await registerVerified(page, 'Report Builder')
    await signIn(page, ...credentials)
    const client = await apiClient(page, ...credentials)
    const { today } = await client.get('/finance/settings')
    const account = await client.post('/accounts', { name: 'Statement bank', account_type: 'BANK', opening_balance: '100.00' })
    const categories = await client.get('/categories')
    for (const [kind, name, amount] of [['INCOME', 'Salary', '250.25'], ['EXPENSE', 'Rent', '26.35']]) {
      await client.post('/transactions', { account_id: account.id, category_id: categories.find(c => c.name === name).id,
        title: `${name} statement`, transaction_type: kind, transaction_date: today, amount })
    }
    await page.goto('/reports')
    const preview = page.getByRole('region', { name: 'Report preview' })
    await expect(preview.getByRole('cell', { name: 'Rent statement' })).toBeVisible()
    const choose = page.getByRole('combobox', { name: 'Report', exact: true })
    for (const report of reports) {
      await test.step(report, async () => {
        const response = page.waitForResponse(r => r.url().startsWith(`${api}/reports/preview?`) &&
          new URL(r.url()).searchParams.get('report') === report)
        if (report === 'monthly') await page.getByRole('button', { name: 'Refresh preview' }).click()
        else await choose.selectOption(report)
        if (report === 'custom') {
          await expect(page.getByRole('button', { name: 'Download PDF' })).toBeDisabled()
          await page.getByLabel('From', { exact: true }).fill(today)
          await page.getByLabel('To', { exact: true }).fill(today)
        }
        const res = await response
        expect(res.status()).toBe(200)
        const data = await res.json()
        expect(data.report).toBe(report)
        expect(data.totals).toMatchObject({ income: '250.25', expenses: '26.35', net_savings: '223.90' })
        if (report === 'income' || report === 'expenses') {
          expect(data.transactions.map(t => t.title)).toEqual([report === 'income' ? 'Salary statement' : 'Rent statement'])
        }
        await expect(preview).toContainText(await choose.locator('option:checked').innerText())
        const bytes = await save(page, 'PDF', `fintrack-${report}.pdf`)
        expect(bytes.subarray(0, 5).toString()).toBe('%PDF-')
        expect(bytes.subarray(-12).toString()).toContain('%%EOF')
      })
    }
  })
}

test.describe('six export datasets support both formats and date validation', () => {
  test('date validation disables export until range is valid', async ({ page }) => {
    await signIn(page, ...await registerVerified(page, 'Export Reader'))
    await page.getByRole('link', { name: 'Export CSV', exact: true }).click()
    const from = page.getByLabel('From', { exact: true })
    await from.fill('2026-04-02')
    await page.getByLabel('To', { exact: true }).fill('2026-04-01')
    await expect(page.getByRole('alert')).toContainText('Choose a valid period')
    for (const format of ['CSV', 'XLSX']) await expect(page.getByRole('button', { name: `Download ${format}` })).toBeDisabled()
    await from.fill('2026-04-01')
    for (const format of ['CSV', 'XLSX']) await expect(page.getByRole('button', { name: `Download ${format}` })).toBeEnabled()
  })

  for (const kind of ['transactions', 'income', 'expenses', 'subscriptions', 'bills', 'occurrences']) {
    test(`${kind} exports CSV and XLSX`, async ({ page }) => {
      await signIn(page, ...await registerVerified(page, 'Export Reader'))
      await page.getByRole('link', { name: 'Export CSV', exact: true }).click()
      const dataset = page.getByLabel('Dataset')
      if (kind !== 'transactions') await dataset.selectOption(kind)
      const csv = await save(page, 'CSV', `fintrack-${kind}.csv`)
      expect(csv.toString().trim().split('\n')).toHaveLength(1)
      expect(csv.toString()).toContain('amount,currency')
      const book = await save(page, 'XLSX', `fintrack-${kind}.xlsx`)
      expect(book.subarray(0, 2).toString()).toBe('PK')
      expect(book.includes(Buffer.from('xl/worksheets/sheet1.xml'))).toBe(true)
    })
  }

  test('export route reset keeps dataset default after reports navigation', async ({ page }) => {
    await signIn(page, ...await registerVerified(page, 'Export Reader'))
    await page.getByRole('link', { name: 'Export CSV', exact: true }).click()
    const dataset = page.getByLabel('Dataset')
    await dataset.selectOption('occurrences')
    await page.getByRole('link', { name: 'PDF reports' }).click()
    await expect(page.getByRole('heading', { name: 'Financial reports' })).toBeVisible()
    await page.getByRole('link', { name: 'CSV exports' }).click()
    await expect(dataset).toHaveValue('transactions')
  })
})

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
