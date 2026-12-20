import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import { expect, test } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

const inbox = process.env.FINTRACK_TEST_INBOX

function findLink(path) {
  for (const file of readdirSync(inbox)) {
    const raw = readFileSync(join(inbox, file), 'utf8').replace(/=\r?\n/g, '').replaceAll('=3D', '=')
    const match = raw.match(new RegExp(`http://127\\.0\\.0\\.1:5184/${path}#token=[a-zA-Z0-9_-]{64}`))
    if (match) return match[0]
  }
}

async function openMail(page, path) {
  await expect.poll(() => Boolean(findLink(path))).toBe(true)
  await page.goto(findLink(path))
  await expect(page).toHaveURL(`/${path}`)
}

async function passwordFields(page, password) {
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password', { exact: true }).fill(password)
}

async function signIn(page, email, password) {
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Welcome, FinTrack Reader' })).toBeVisible()
}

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
  const email = 'browser@example.com'
  const initial = randomUUID() + ' ₹'
  const changed = randomUUID() + ' नई'
  await page.goto('/register')
  await page.getByLabel('Full name').fill('FinTrack Reader')
  await page.getByLabel('Email address').fill(email)
  await passwordFields(page, initial)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Check your email')).toBeVisible()
  await openMail(page, 'verify-email')
  await page.getByRole('button', { name: 'Verify email' }).click()
  await expect(page).toHaveURL('/login')
  await signIn(page, email, initial)
  const before = (await context.cookies()).find((item) => item.name === 'fintrack_refresh')
  expect(before.httpOnly).toBe(true)
  await page.reload()
  await expect(page.getByText(email, { exact: false })).toBeVisible()
  const after = (await context.cookies()).find((item) => item.name === 'fintrack_refresh')
  expect(before.value !== after.value).toBe(true)
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0)
  await page.goto('/admin')
  await expect(page).toHaveURL('/unauthorized')
  await page.getByRole('link', { name: 'Back to your account' }).click()
  const other = await context.newPage()
  await other.goto('/dashboard')
  await expect(other.getByText(/Welcome, FinTrack Reader/)).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(other).toHaveURL('/login')
  await expect(page).toHaveURL('/login')
  await other.close()
  await page.getByRole('link', { name: 'Forgot password?' }).click()
  await expect(page.getByRole('heading', { name: 'Forgot your password?' })).toBeVisible()
  await page.getByLabel('Email address').fill(email)
  await page.getByRole('button', { name: 'Send reset link' }).click()
  await expect(page.getByText('Check your email')).toBeVisible()
  await openMail(page, 'reset-password')
  await passwordFields(page, changed)
  await page.getByRole('button', { name: 'Reset password' }).click()
  await expect(page).toHaveURL('/login')
  await signIn(page, email, changed)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.goto('/dashboard')
  await expect(page).toHaveURL('/login')
})
