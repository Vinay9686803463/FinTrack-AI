import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'
const api = process.env.VITE_API_BASE_URL
test.use({ actionTimeout: 8000 })
function monthDate(monthsBack, day = 1) {
  const now = new Date()
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - monthsBack, day))
  return d.toISOString().slice(0, 10)
}
async function apiClient(page, email, password) {
  const res = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email, password } })
  const token = (await res.json()).access_token
  const headers = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  return {
    async post(path, data) { const r = await page.request.post(`${api}${path}`, { headers, data }); expect(r.status(), await r.text()).toBe(201); return r.json() },
    async get(path) { const r = await page.request.get(`${api}${path}`, { headers }); expect(r.status()).toBe(200); return r.json() },
  }
}
test('debug savings', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Debug User')
  await signIn(page, email, password, name)
  const client = await apiClient(page, email, password)
  const account = await client.post('/accounts', { name: 'Main', account_type: 'BANK', opening_balance: '10000.00', currency: 'INR' })
  const categories = await client.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  await client.post('/subscriptions', { name: 'Streaming', account_id: account.id, category_id: expense.id, amount: '600.00', billing_cycle: 'MONTHLY', currency: 'INR', start_date: monthDate(2,1), next_renewal_date: monthDate(-1,1) })
  const loginRes = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email, password } })
  const token = (await loginRes.json()).access_token
  const auth = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  await page.request.post(`${api}/savings-recs/generate?currency=INR`, { headers: auth })
  page.on('response', async r => { if (r.url().includes('savings-recs')) console.log('RESP', r.status(), r.url(), JSON.stringify(await r.json().catch(()=>null)).slice(0,500)) })
  await page.goto('/savings-insights')
  await page.waitForTimeout(2000)
  console.log('BODY=' + (await page.locator('main').innerText()).slice(0,500))
})
