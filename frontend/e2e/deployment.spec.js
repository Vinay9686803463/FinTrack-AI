import { expect, test } from '@playwright/test'

test('Step 10 deployment readiness: SPA refresh, health headers and CSRF rejection', async ({ page, request }) => {
  const apiBase = process.env.VITE_API_BASE_URL
  const apiOrigin = new URL(apiBase).origin
  const webOrigin = 'http://127.0.0.1:5184'

  // Nested/direct routes and browser reloads must keep serving the SPA shell.
  await page.goto('/login')
  await expect(page.locator('.auth-panel h1')).toBeVisible()
  await page.reload()
  await expect(page.locator('.auth-panel h1')).toBeVisible()
  await page.goto('/register')
  await page.reload()
  await expect(page.locator('.auth-panel h1')).toBeVisible()

  // Minimal liveness/readiness responses carry no-store and defensive headers.
  const health = await request.get(`${apiOrigin}/api/health`)
  expect(health.status()).toBe(200)
  expect((await health.json()).service).toContain('FinTrack')
  expect(health.headers()['cache-control']).toBe('no-store')
  expect(health.headers()['content-security-policy']).toBe("default-src 'none'; frame-ancestors 'none'")
  expect(health.headers()['x-content-type-options']).toBe('nosniff')
  expect(health.headers()['x-request-id']).toMatch(/^[0-9a-f]{32}$/)
  const ready = await request.get(`${apiOrigin}/api/health/ready`)
  expect(ready.status()).toBe(200)
  expect(await ready.json()).toEqual({ status: 'ready', checks: { database: 'up' } })

  // Exact-origin CSRF protection rejects missing custom header or foreign Origin.
  const login = `${apiBase}/auth/login`
  const data = { email: 'nobody@example.com', password: 'not-a-real-password' }
  const missingHeader = await request.post(login, { headers: { Origin: webOrigin }, data })
  expect(missingHeader.status()).toBe(403)
  const foreignOrigin = await request.post(login, {
    headers: { Origin: 'https://evil.example', 'X-FinTrack-CSRF': '1' },
    data,
  })
  expect(foreignOrigin.status()).toBe(403)
  const accepted = await request.post(login, {
    headers: { Origin: webOrigin, 'X-FinTrack-CSRF': '1' },
    data,
  })
  expect(accepted.status()).toBe(401)
})
