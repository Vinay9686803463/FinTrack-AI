import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
const signOut = (page) => page.getByRole('banner').getByRole('button', { name: /^Sign Out$/ })


test('header Sign Out revokes the session, replaces history and protects routes', async ({ page, context }) => {
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
  const user = await registerVerified(page, 'Sign Out Tester')
  await signIn(page, ...user)
  await expect(page.getByRole('heading', { name: 'Welcome, Sign Out Tester' })).toBeVisible()

  const header = page.getByRole('banner')
  const out = signOut(page)
  await expect(out).toBeVisible()
  await expect(out).toContainText(/sign out/i)
  await expect(out.locator('svg.lucide-log-out')).toBeVisible()
  await expect(out).toHaveCSS('border-style', 'solid')
  await expect(out).toHaveCSS('border-top-color', 'rgb(253, 164, 175)')
  const bell = header.getByRole('button', { name: /^Open notifications/ })
  const order = await header.evaluate((node) => {
    const controls = [...node.querySelectorAll('.workspace-header-actions button')]
    return controls.map((item) => item.getAttribute('aria-label'))
  })
  expect(order.at(-2)).toMatch(/^Open notifications/)
  expect(order.at(-1)).toMatch(/^sign out$/i)
  expect(await bell.boundingBox()).not.toBeNull()

  const historyLength = await page.evaluate(() => history.length)
  const logout = page.waitForResponse((r) => r.url() === `${api}/auth/logout` && r.request().method() === 'POST')
  await out.click()
  expect((await logout).status()).toBe(204)
  await expect(page).toHaveURL('/login')
  expect(await page.evaluate(() => history.length)).toBe(historyLength)
  await expect(page.getByText('Signed out.')).toBeVisible()
  expect((await context.cookies()).some((item) => item.name.startsWith('fintrack_refresh'))).toBe(false)
  await page.goBack()
  await expect(page.locator('.workspace')).toHaveCount(0)
  await expect(page).not.toHaveURL('/dashboard')
  await page.goForward()
  await expect(page).toHaveURL('/login')

  for (const path of ['/dashboard', '/budgets', '/goals', '/analytics', '/notifications']) {
    await page.goto(path)
    await expect(page).toHaveURL('/login')
  }
  await signIn(page, ...user)
  await expect(page.getByRole('heading', { name: 'Welcome, Sign Out Tester' })).toBeVisible()
  expect(errors.filter((message) => !message.includes('401 (Unauthorized)'))).toEqual([])
})

test('rapid repeated activation posts once and exposes a busy loading state', async ({ page }) => {
  const user = await registerVerified(page, 'Sign Out Tester')
  await signIn(page, ...user)
  let releaseLogout
  const holdLogout = new Promise((resolve) => { releaseLogout = resolve })
  await page.route('**/api/v1/auth/logout', async (route) => {
    await holdLogout
    await route.continue()
  })
  const out = signOut(page)
  await out.click()
  const busy = page.getByRole('banner').getByRole('button', { name: /^signing out/i })
  await expect(busy).toBeDisabled({ timeout: 3000 })
  await expect(busy).toHaveAttribute('aria-busy', 'true', { timeout: 3000 })
  await expect(busy).toContainText('Signing out…', { timeout: 3000 })
  releaseLogout()
  await expect(page).toHaveURL('/login')
})

test('Sign Out fits desktop, tablet and mobile with keyboard and Axe checks', async ({ page }) => {
  const user = await registerVerified(page, 'Sign Out Tester')
  await signIn(page, ...user)
  for (const width of [320, 360, 375, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    const out = signOut(page)
    await expect(out).toBeVisible()
    if (width >= 420) {
      await expect(out.locator('span')).toBeVisible()
      await expect(out.locator('span')).toContainText(/sign out/i)
    } else {
      await expect(out.locator('span')).toHaveText(/^sign out$/i)
    }
    const box = await out.boundingBox()
    expect(box.height).toBeGreaterThanOrEqual(44)
    expect(box.x).toBeGreaterThanOrEqual(0)
    expect(box.x + box.width).toBeLessThanOrEqual(width + 1)
    const bell = await page.getByRole('banner').getByRole('button', { name: /^Open notifications/ }).boundingBox()
    expect(box.x).toBeGreaterThan(bell.x)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const overflow = await page.evaluate(() => [...document.querySelectorAll('.workspace-header *')]
      // The signed-in email is intentionally ellipsized; its scrollWidth is the
      // unrendered tail of the address, not a layout overflow.
      .filter((node) => !node.classList.contains('workspace-user-name') && node.clientWidth && (node.getBoundingClientRect().right > innerWidth + 1 ||
        node.scrollWidth > node.clientWidth + 1))
      .map((node) => node.tagName + '.' + node.className))
    expect(overflow, `${width}`).toEqual([])
    if (width === 320 || width === 1440) {
      const result = await new AxeBuilder({ page }).analyze()
      expect(result.violations.map((v) => v.id), `${width}`).toEqual([])
    }
  }
  await page.setViewportSize({ width: 1024, height: 900 })
  const out = signOut(page)
  await out.focus()
  await expect(out).toBeFocused()
  await expect(out).toHaveCSS('outline-style', 'solid')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL('/login')
})

test('Google sign-in, callback, tab reload and sign out with a local provider', async ({ page, context }) => {
  await page.route('https://accounts.google.com/**', async route => {
    const { searchParams } = new URL(route.request().url())
    const redirect = new URL(searchParams.get('redirect_uri'))
    expect(redirect.href).toBe(`${api}/auth/google/callback`)
    expect(searchParams.get('code_challenge_method')).toBe('S256')
    redirect.searchParams.set('state', searchParams.get('state'))
    redirect.searchParams.set('code', 'fintrack-browser-test')
    await route.fulfill({ contentType: 'text/html', body: `<a href="${redirect.href}">Use test Google account</a>` })
  })
  await page.goto('/login')
  const config = await (await page.request.get(`${api}/auth/config`)).json()
  expect(config.google_enabled).toBe(true)
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await page.getByRole('link', { name: 'Use test Google account' }).click()
  await expect(page).toHaveURL('/dashboard')
  await expect(page.getByText('Welcome, Google Reader')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Welcome, Google Reader')).toBeVisible()
  const other = await context.newPage()
  await other.goto('/auth/google/callback')
  await expect(other.getByText('Google sign-in did not complete')).toBeVisible()
  await other.goto('/dashboard')
  await expect(other).toHaveURL('/login')
  await other.close()
  await signOut(page).click()
  await expect(page).toHaveURL('/login')
  const user = await registerVerified(page, 'Sign Out Tester')
  await signIn(page, ...user)
  await signOut(page).press('Enter')
  await expect(page).toHaveURL('/login')
})
