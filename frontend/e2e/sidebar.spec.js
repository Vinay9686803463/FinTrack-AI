import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
// Sidebar label, SPA route, primary API read, visible loading message, optional heading.
const groups = {
  ledger: [
    ['Dashboard', 'dashboard', 'analytics/dashboard', 'charts', /^Welcome,/],
    ['Analytics', 'analytics', 'analytics/overview', 'charts'],
    ['Accounts', 'accounts', 'accounts', 'accounts'],
    ['Transactions', 'transactions', 'transactions', 'transactions'],
    ['Income', 'income', 'transactions', 'transactions'],
    ['Expenses', 'expenses', 'transactions', 'transactions'],
  ],
  organization: [
    ['Categories', 'categories', 'categories', 'categories'],
    ['Transfers', 'transfers', 'transfers', 'transfers'],
    ['Tags', 'tags', 'tags', 'tags'],
    ['Recurring', 'recurring', 'recurring', 'recurring', 'Recurring transactions'],
    ['Subscriptions', 'subscriptions', 'subscriptions', 'subscriptions'],
    ['Bills', 'bills', 'bills', 'bills'],
  ],
  planning: [
    ['Budgets', 'budgets', 'budgets/summary', 'budget summary'],
    ['Savings Goals', 'goals', 'goals/summary', 'goal summary', 'Savings goals'],
    ['Notifications', 'notifications', 'notifications', 'notifications'],
    ['Forecast', 'forecast', 'forecast/summary', 'forecast', 'Forecasting'],
    ['Unusual spending', 'anomalies', 'anomaly/user', 'unusual spending signals'],
    ['Savings insights', 'savings-insights', 'savings-recs', 'savings insights'],
  ],
  documents: [
    ['Receipts', 'receipts', 'receipts', 'receipts'],
    ['Import CSV', 'imports', 'imports', 'imports', 'Import transactions'],
    ['Export CSV', 'exports', 'accounts', 'accounts', 'Export data'],
    ['Reports', 'reports', 'reports/preview', 'preview', 'Financial reports'],
    ['AI Assistant', 'ai-assistant', 'ai/conversations', 'conversations'],
  ],
}

test.use({ actionTimeout: 8000 })

for (const [group, routes] of Object.entries(groups)) {
  test(`sidebar ${group}: protected links, reload, read failure and recovery`, async ({ page }) => {
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    for (const [, path] of routes) {
      await page.goto(`/${path}`)
      await expect(page).toHaveURL('/login')
      await expect(page.locator('.workspace')).toHaveCount(0)
    }
    await signIn(page, ...await registerVerified(page, 'Sidebar Reader'))
    const main = page.getByRole('main')
    const nav = page.getByRole('navigation', { name: 'Workspace' })
    await expect(nav.getByRole('link')).toHaveCount(Object.values(groups).flat().length)
    await expect(nav.locator('.nav-section')).toHaveText(['Money', 'Planning', 'Insights', 'Data & reports'])
    await button(page, 'Collapse sidebar').click()
    await expect(button(page, 'Expand sidebar')).toHaveAttribute('aria-pressed', 'true')
    await expect(nav.locator('a span').first()).toBeHidden()
    for (const [label, path, resource, loading, heading = label] of routes) {
      await test.step(label, async () => {
        const link = nav.getByRole('link', { name: label, exact: true })
        await expect(link).toHaveAttribute('href', `/${path}`)
        await link.click()
        await expect(page).toHaveURL(`/${path}`)
        await expect(link).toHaveAttribute('aria-current', 'page')
        await expect(main.locator('h1')).toHaveText(heading)
        await expect(main.locator('.skeleton')).toHaveCount(0)
        await expect(main.getByRole('alert')).toHaveCount(0)
        // Hold the first uncached read on reload. Ignore the header's unread preview.
        const matches = url => url.origin + url.pathname === `${api}/${resource}` && !url.searchParams.has('unread_only')
        let release
        const gate = new Promise(resolve => { release = resolve })
        await page.route(matches, async route => {
          await gate
          await route.fulfill({ status: 429, json: { error: { message: 'Try again.' } } })
        })
        try {
          await page.reload()
          await expect(main.getByText(`Loading ${loading}…`, { exact: true })).toBeVisible()
          await expect(button(page, 'Expand sidebar')).toBeVisible()
          await expect(link).toHaveAttribute('aria-current', 'page')
        } finally {
          release()
        }
        const alert = main.getByRole('alert')
        await expect(alert).toBeVisible()
        await page.unroute(matches)
        await Promise.all([
          page.waitForResponse(r => matches(new URL(r.url())) && r.ok()),
          main.getByRole('button', { name: /^Retry/ }).click(),
        ])
        await expect(alert).toHaveCount(0)
        await expect(main.locator('h1')).toHaveText(heading)
        await page.setViewportSize({ width: 360, height: 800 })
        await button(page, 'Open menu').click()
        await expect(link.locator('span')).toBeVisible()
        await link.click()
        await expect(page.getByRole('dialog', { name: 'Workspace menu' })).toHaveCount(0)
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
        await page.setViewportSize({ width: 1280, height: 800 })
      })
    }
    await button(page, 'Expand sidebar').click()
    await page.reload()
    await expect(button(page, 'Collapse sidebar')).toBeVisible()
    await expect(nav.locator('a span').first()).toBeVisible()
    expect(errors).toEqual([])
  })
}

test('mobile menu closes, switches both themes and signs out across reload', async ({ page }) => {
  await signIn(page, ...await registerVerified(page, 'Menu Reader'))
  await page.setViewportSize({ width: 390, height: 844 })
  const menu = page.getByRole('dialog', { name: 'Workspace menu' })
  await button(page, 'Open menu').click()
  await button(menu, 'Close menu').click()
  await expect(menu).toBeHidden()
  for (const theme of ['light', 'dark']) {
    await button(page, 'Open menu').click()
    await button(menu, theme === 'light' ? 'Light mode' : 'Dark mode').click()
    await expect(page.locator('.workspace')).toHaveClass(new RegExp(`theme-${theme}`))
    await page.reload()
    await expect(page.getByText('Welcome to your workspace')).toBeVisible()
    await expect(page.locator('.workspace')).toHaveClass(new RegExp(`theme-${theme}`))
  }
  await button(page, 'Open menu').click()
  await button(menu, 'Sign out').click()
  await expect(page).toHaveURL('/login')
  await page.goBack()
  await expect(page.locator('.workspace')).toHaveCount(0)
  await page.goto('/ai-assistant')
  await expect(page).toHaveURL('/login')
})
