import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'
const api = process.env.VITE_API_BASE_URL

test('debug overflow', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Forecast User')
  await signIn(page, email, password, name)
  const login = await page.request.post(`${api}/auth/login`, {
    headers: { Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' },
    data: { email, password },
  })
  const token = (await login.json()).access_token
  const h = { Authorization: `Bearer ${token}`, Origin: 'http://127.0.0.1:5184', 'X-FinTrack-CSRF': '1' }
  const post = (path, data) => page.request.post(`${api}${path}`, { headers: h, data })
  const categories = (await (await page.request.get(`${api}/categories`, { headers: h })).json())
  const expense = categories.find((c) => c.category_type === 'EXPENSE')
  const income = categories.find((c) => c.category_type === 'INCOME')
  const cash = await (await post('/accounts', { name: 'Forecast Wallet', account_type: 'BANK', opening_balance: '1000.00', currency: 'INR' })).json()
  for (let i=1;i<=3;i++) {
    await post('/transactions', { account_id: cash.id, category_id: expense.id, transaction_type: 'EXPENSE', title: `E${i}`, amount: '100.00', transaction_date: `2026-0${i}-10` })
    await post('/transactions', { account_id: cash.id, category_id: income.id, transaction_type: 'INCOME', title: `I${i}`, amount: '500.00', transaction_date: `2026-0${i}-05` })
  }
  await page.goto('/forecast')
  await page.getByRole('heading', { name: 'Forecasting', level: 1 }).waitFor()
  await page.waitForTimeout(1000)
  await page.setViewportSize({ width: 360, height: 800 })
  await page.waitForTimeout(500)
  const data = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth
    const sw = document.documentElement.scrollWidth
    const offenders = [...document.querySelectorAll('body *')].map(el => {
      const r = el.getBoundingClientRect()
      return { tag: el.tagName.toLowerCase(), classes: (el.className && el.className.toString ? el.className.toString().slice(0,80) : ''), left: r.left, right: r.right, width: r.width, overflow: r.right - vw, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth }
    }).filter(x => x.right > vw + 2 || x.left < -2).sort((a,b)=>b.overflow-a.overflow).slice(0,15)
    return { vw, sw, offenders }
  })
  console.log('OVERFLOW:' + JSON.stringify(data))
})
