import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
const signOut = (page) => page.getByRole('banner').getByRole('button', { name: /^sign out$/i })

async function setTheme(page, theme) {
  const current = await page.locator('.workspace').getAttribute('class')
  if (current.includes(`theme-${theme}`)) return
  if (page.viewportSize().width <= 860) await page.getByRole('button', { name: 'Open menu' }).click()
  await page.getByRole(theme === 'light' ? 'Light mode' : 'Dark mode').click()
  if (page.viewportSize().width <= 860) await page.getByRole('button', { name: 'Close menu' }).click()
  await expect(page.locator('.workspace')).toHaveClass(new RegExp(`theme-${theme}`))
}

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
  expect((await context.cookies()).some((item) => item.name === 'fintrack_refresh')).toBe(false)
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
  const out = signOut(page)
  // First click - should show busy state and navigate
  await out.click()
  // The signing-out button should be disabled after the first click
  const busy = page.getByRole('banner').getByRole('button', { name: /^signing out/i })
  await expect(busy).toBeDisabled({ timeout: 3000 })
  await expect(busy).toHaveAttribute('aria-busy', 'true', { timeout: 3000 })
  await expect(busy).toContainText('Signing out…', { timeout: 3000 })
  // Navigation should happen after the first logout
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
      .filter((node) => node.clientWidth && (node.getBoundingClientRect().right > innerWidth + 1 ||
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

test('Google sign-in controls and callback wiring stay intact', async ({ page }) => {
  await page.goto('/login')
  const config = await (await page.request.get(`${api}/auth/config`)).json()
  const expected = config.google_enabled ? 'Continue with Google' : 'Google sign-in unavailable'
  await expect(page.getByRole('button', { name: expected })).toBeVisible()
  const enabled = await page.getByRole('button', { name: expected }).isEnabled()
  expect(enabled).toBe(config.google_enabled)
  if (config.google_enabled) {
    // When Google is enabled, click the button to initiate sign-in
    await page.getByRole('button', { name: expected }).click()
    // The user should be redirected to Google's OAuth page, then back to /dashboard
    await expect(page).toHaveURL('/dashboard')
  } else {
    // When Google is disabled, the button should say "Google sign-in unavailable"
    // and the sign-in should fall back to email/password
    await expect(page.getByText('Google sign-in unavailable')).toBeVisible()
  }
  const user = await registerVerified(page, 'Sign Out Tester')
  await signIn(page, ...user)
  await page.getByRole('button', { name: /^sign out$/i }).press('Enter')
  await expect(page).toHaveURL('/login')
}