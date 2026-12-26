import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'
const api = process.env.VITE_API_BASE_URL
test.use({ actionTimeout: 8000 })
function daysAgo(days) { const d = new Date(); d.setUTCDate(d.getUTCDate() - days); return d.toISOString().slice(0, 10) }
async function apiClient(page, email, password) {
  const res = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email, password } })
  const token = (await res.json()).access_token
  const headers = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  return {
    async post(path, data) { const r = await page.request.post(`${api}${path}`, { headers, data }); expect(r.status(), await r.text()).toBe(201); return r.json() },
    async get(path) { const r = await page.request.get(`${api}${path}`, { headers }); expect(r.status()).toBe(200); return r.json() },
  }
}
test('debug anomalies', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Debug Anomaly')
  await signIn(page, email, password, name)
  const client = await apiClient(page, email, password)
  const account = await client.post('/accounts', { name: 'Main', account_type: 'BANK', opening_balance: '50000.00', currency: 'INR' })
  const categories = await client.get('/categories')
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  for (const days of [180,150,120,90,60,30]) await client.post('/transactions', { account_id: account.id, category_id: expense.id, transaction_type: 'EXPENSE', title: 'Regular', amount: '100.00', transaction_date: daysAgo(days) })
  await client.post('/transactions', { account_id: account.id, category_id: expense.id, transaction_type: 'EXPENSE', title: 'Laptop spike', amount: '9000.00', transaction_date: daysAgo(2) })
  const loginRes = await page.request.post(`${api}/auth/login`, { headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }, data: { email, password } })
  const token = (await loginRes.json()).access_token
  const auth = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const gen = await page.request.post(`${api}/anomaly/generate?currency=INR`, { headers: auth })
  console.log('GEN', gen.status(), JSON.stringify(await gen.json()))
  const listed = await page.request.get(`${api}/anomaly/user?currency=INR`, { headers: auth })
  console.log('LIST', JSON.stringify(await listed.json()).slice(0,300))
  page.on('response', async r => { if (r.url().includes('anomaly')) console.log('RESP', r.status(), r.url().slice(-60)) })
  await page.goto('/anomalies')
  await page.waitForTimeout(2000)
  console.log('BODY=' + (await page.locator('main').innerText()).slice(0,700))
})
