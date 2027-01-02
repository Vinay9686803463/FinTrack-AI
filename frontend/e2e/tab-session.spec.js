import { expect, test } from '@playwright/test'
import { signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
const reader = [process.env.FINTRACK_SAMPLE_EMAIL, process.env.FINTRACK_SAMPLE_PASSWORD, 'Test Reader']
const cookies = async context => (await context.cookies()).filter(c => c.name.startsWith('fintrack_refresh_'))

for (const remember of [false, true]) {
  test(`reload rotates, closing the tab ends access (Remember me: ${remember})`, async ({ page, context }) => {
    await page.goto('/login')
    const checkbox = page.getByRole('checkbox', { name: 'Remember me in this tab' })
    await checkbox.setChecked(remember)
    await signIn(page, ...reader)
    const [before] = await cookies(context)
    expect(before).toMatchObject({ httpOnly: true, expires: -1, path: '/api/v1/auth' })
    await page.reload()
    await expect(page.getByText('Welcome, Test Reader')).toBeVisible()
    const [after] = await cookies(context)
    expect(after.expires).toBe(-1)
    expect(after.value !== before.value).toBe(true)
    const storage = await page.evaluate(() => ({
      session: sessionStorage.length,
      local: Object.keys(localStorage).sort(),
    }))
    expect(storage.session).toBe(0)
    // Theme/sidebar preferences may be persisted; auth/session state must not be.
    expect(storage.local.filter((k) => !['ft.sidebar', 'ft.theme'].includes(k))).toEqual([])
    await page.close()

    const reopened = await context.newPage()
    let refreshes = 0
    reopened.on('request', request => { if (request.url() === `${api}/auth/refresh`) refreshes++ })
    await reopened.goto('/dashboard')
    await expect(reopened).toHaveURL('/login')
    await reopened.reload()
    await expect(reopened.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
    expect(refreshes).toBe(0)
    // Even a direct request with the shared jar and valid CSRF cannot restore.
    const result = await reopened.request.post(`${api}/auth/refresh`, {
      headers: { Origin: new URL(reopened.url()).origin, 'X-FinTrack-CSRF': '1' },
    })
    expect(result.status()).toBe(401)
    expect(await cookies(context)).toHaveLength(1)
    await signIn(reopened, ...reader)
  })
}

test('a copied tab starts signed out; two logins keep their own accounts through reload', async ({ page, context }) => {
  await page.goto('/login')
  await signIn(page, ...reader)
  const newPage = page.waitForEvent('popup')
  await page.evaluate(() => { window.open('/dashboard', '_blank') })
  const other = await newPage
  await expect(other).toHaveURL('/login')
  await signIn(other, 'admin@example.com', reader[1], 'Test Administrator')
  expect(await cookies(context)).toHaveLength(2)
  await Promise.all([page.reload(), other.reload()])
  await expect(page.getByText('Welcome, Test Reader')).toBeVisible()
  await expect(other.getByText('Welcome, Test Administrator')).toBeVisible()
  await other.getByRole('banner').getByRole('button', { name: /^Sign Out$/ }).click()
  await expect(page).toHaveURL('/login')
  await expect(other).toHaveURL('/login')
  expect(await cookies(context)).toHaveLength(0)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
})

test('a restored copy of the previous document’s storage cannot restore access', async ({ page, context }) => {
  await page.goto('/login')
  await signIn(page, ...reader)
  // Model a browser that snapshots the old tab at close, cookies included.
  const snapshot = await page.evaluate(() => {
    window.dispatchEvent(new PageTransitionEvent('pagehide'))
    return Object.entries(sessionStorage)
  })
  expect(snapshot.length).toBe(1)
  await page.close()
  const restored = await context.newPage()
  await restored.addInitScript(entries => {
    for (const [key, value] of entries) sessionStorage.setItem(key, value)
  }, snapshot)
  await restored.goto('/dashboard')
  await expect(restored).toHaveURL('/login')
  expect(await restored.evaluate(() => sessionStorage.length)).toBe(0)
})

test('a frozen private page returns to sign in on a persisted pageshow', async ({ page }) => {
  await page.goto('/login')
  await signIn(page, ...reader)
  await page.evaluate(() => {
    window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }))
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
  })
  await expect(page).toHaveURL('/login')
  await expect(page.locator('.workspace')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
})

test('an expired refresh on reload ends the session without a retry loop', async ({ page }) => {
  await page.goto('/login')
  await signIn(page, ...reader)
  let refreshes = 0
  await page.route(`${api}/auth/refresh`, route => {
    refreshes++
    return route.fulfill({ status: 401, json: { error: { message: 'Sign in again to continue.' } } })
  })
  await page.reload()
  await expect(page).toHaveURL('/login')
  await expect(page.getByText('Your session ended. Please sign in again.')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  expect(refreshes).toBe(1)
})
