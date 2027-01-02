import { randomUUID } from 'node:crypto'
import { expect, test } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { openMail, passwordFields, signIn } from './authHelpers.js'

test('welcome page, product tour, preview, FAQ and login navigation', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Chart period').selectOption('Last year')
  await page.getByRole('button', { name: 'Hide example amounts' }).click()
  await expect(page.getByRole('button', { name: 'Show example amounts' })).toBeVisible()
  await page.getByRole('button', { name: 'How it works' }).first().click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).not.toBeVisible()
  await page.getByText('Which currency does FinTrack AI use?').click()
  await expect(page.getByText(/Indian rupees \(INR\)/)).toBeVisible()
  await page.getByRole('link', { name: 'Sign In' }).click()
  await expect(page).toHaveURL('/login')
})

for (const width of [360, 390, 768, 1024, 1440]) {
  test(`keyboard, forms and responsive layout at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    // Exercise the disabled-provider UI even in the mock Google harness.
    await page.route('**/auth/config', route => route.fulfill({ json: { google_enabled: false, has_session: false } }))
    await page.goto('/dashboard')
    await expect(page).toHaveURL('/login')
    await expect(page.getByRole('button', { name: 'Google sign-in unavailable' })).toBeDisabled()
    await page.getByLabel('Password', { exact: true }).focus()
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Show password' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.locator('#password')).toHaveAttribute('type', 'text')
    for (const path of ['/login', '/register', '/forgot-password', '/check-email', '/verify-email', '/reset-password']) {
      await page.goto(path)
      await expect(page.locator('.auth-panel h1')).toBeVisible()
      await page.evaluate(() => document.fonts.ready)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      const panel = await page.locator('.auth-panel').boundingBox()
      expect(panel.x).toBeGreaterThanOrEqual(0)
      expect(panel.x + panel.width).toBeLessThanOrEqual(width)
      if ((width === 390 || width === 1440) && ['/login', '/register'].includes(path)) {
        const result = await new AxeBuilder({ page }).analyze()
        expect(result.violations.map((v) => v.id)).toEqual([])
      }
    }
  })
}

test('register, explicitly verify, sign in, restore, deny admin, sync logout and reset', async ({ page, context }) => {
  const errors = []
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
  const email = 'browser@example.com'
  const initial = randomUUID() + ' ₹'
  const changed = randomUUID() + ' नई'
  await page.goto('/register')
  await page.getByLabel('Full name').fill('FinTrack Reader')
  await page.getByLabel('Email address').fill(email)
  await passwordFields(page, initial)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Check your email')).toBeVisible()
  await openMail(page, 'verify-email', email)
  await page.getByRole('button', { name: 'Verify email' }).click()
  await expect(page).toHaveURL('/login')
  await signIn(page, email, initial)
  const before = (await context.cookies()).find((item) => item.name.startsWith('fintrack_refresh_'))
  expect(before.httpOnly).toBe(true)
  expect(before.expires).toBe(-1)
  await page.reload()
  await expect(page.getByText(email, { exact: false })).toBeVisible()
  const after = (await context.cookies()).find((item) => item.name === before.name)
  expect(after.expires).toBe(-1)
  expect(before.value !== after.value).toBe(true)
  const storage = await page.evaluate(() => ({
    session: sessionStorage.length,
    local: Object.keys(localStorage).sort(),
  }))
  expect(storage.session).toBe(0)
  // Theme/sidebar preferences may be persisted; auth/session state must not be.
  expect(storage.local.filter((k) => !['ft.sidebar', 'ft.theme'].includes(k))).toEqual([])
  await page.goto('/admin')
  await expect(page).toHaveURL('/unauthorized')
  await page.getByRole('link', { name: 'Back to your account' }).click()
  const other = await context.newPage()
  await other.goto('/dashboard')
  await expect(other).toHaveURL('/login')
  await signIn(other, email, initial)
  await page.locator('.workspace-header-actions').getByRole('button', { name: 'Sign out' }).click()
  await expect(other).toHaveURL('/login')
  await expect(page).toHaveURL('/login')
  await other.close()
  await page.getByRole('link', { name: 'Forgot password?' }).click()
  await expect(page.getByRole('heading', { name: 'Forgot your password?' })).toBeVisible()
  await page.getByLabel('Email address').fill(email)
  await page.getByRole('button', { name: 'Send reset link' }).click()
  await expect(page.getByText('Check your email')).toBeVisible()
  await openMail(page, 'reset-password', email)
  await passwordFields(page, changed)
  await page.getByRole('button', { name: 'Reset password' }).click()
  await expect(page).toHaveURL('/login')
  await signIn(page, email, changed)
  await page.locator('.workspace-header-actions').getByRole('button', { name: 'Sign out' }).click()
  await page.goto('/dashboard')
  await expect(page).toHaveURL('/login')
  expect(errors.filter((message) => !message.includes('401 (Unauthorized)'))).toEqual([])
})

test('remote session revocation ends a protected tab without a broadcast', async ({ page }) => {
  const errors = []
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
  const email = `revoked-${randomUUID().slice(0, 8)}@example.com`
  const password = randomUUID() + ' ₹'
  await page.goto('/register')
  await page.getByLabel('Full name').fill('FinTrack Reader')
  await page.getByLabel('Email address').fill(email)
  await passwordFields(page, password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await openMail(page, 'verify-email', email)
  await page.getByRole('button', { name: 'Verify email' }).click()
  await expect(page).toHaveURL('/login')
  await signIn(page, email, password)
  const response = await page.evaluate(async (base) => fetch(`${base}/auth/logout`, {
    method: 'POST',
    credentials: 'include',
    headers: { Origin: window.location.origin, 'X-FinTrack-CSRF': '1' },
  }).then((result) => result.status), process.env.VITE_API_BASE_URL)
  expect(response).toBe(204)
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await expect(page).toHaveURL('/login')
  expect(errors.filter((message) => !message.includes('401 (Unauthorized)'))).toEqual([])
})

test('header sign out clears protected workspace access and stays responsive', async ({ page }) => {
  const errors = []
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
  const email = `signout-${randomUUID().slice(0, 8)}@example.com`
  const password = randomUUID() + ' ₹'
  await page.goto('/register')
  await page.getByLabel('Full name').fill('FinTrack Reader')
  await page.getByLabel('Email address').fill(email)
  await passwordFields(page, password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await openMail(page, 'verify-email', email)
  await page.getByRole('button', { name: 'Verify email' }).click()
  await expect(page).toHaveURL('/login')
  await signIn(page, email, password)

  for (const width of [320, 360, 375, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/dashboard')
    await expect(page.locator('.workspace-header-actions').getByRole('button', { name: 'Sign out' })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }

  await page.setViewportSize({ width: 390, height: 900 })
  await page.goto('/dashboard')
  const signOut = page.locator('.workspace-header-actions').getByRole('button', { name: 'Sign out' })
  await signOut.focus()
  await expect(signOut).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL('/login')
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeVisible()

  await page.goBack()
  await expect(page).not.toHaveURL('/dashboard')
  await page.goto('/dashboard')
  await expect(page).toHaveURL('/login')

  const protectedResponse = await page.evaluate(async (base) => fetch(`${base}/auth/me`, {
    credentials: 'include',
    headers: { 'X-FinTrack-CSRF': '1' },
  }).then((result) => result.status), process.env.VITE_API_BASE_URL)
  expect(protectedResponse).toBe(401)

  const unexpected = errors.filter((message) => !message.includes('401 (Unauthorized)') && !message.includes('Failed to load resource'))
  expect(unexpected).toEqual([])
})
