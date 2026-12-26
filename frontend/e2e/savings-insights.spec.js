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

test('savings insights page shows empty state and supports navigation', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'Savings User')
  await signIn(page, email, password, name)
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Savings insights' }).click()
  await expect(page.getByRole('heading', { name: 'Savings insights', level: 1 })).toBeVisible()
  await expect(page.getByText(/No savings recommendations/)).toBeAttached()
  await page.goto('/savings-insights')
  await expect(page.getByRole('heading', { name: 'Savings insights', level: 1 })).toBeVisible()
  await page.waitForTimeout(1000)
  console.log('URL=' + page.url())
  console.log('BODY=' + await page.locator('main').innerText())
  await expect(page.locator('tbody td').getByText('Review subscription: Streaming').first()).toBeAttached()
})
