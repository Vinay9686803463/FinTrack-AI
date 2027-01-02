import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const combo = (scope, name) => scope.getByRole('combobox', { name, exact: true })
const field = (scope, name) => scope.getByLabel(name, { exact: true })
const article = (page, name) => page.getByRole('article', { name, exact: true })
const metric = (page, name) => page.locator('.stat-card').filter({ has: page.getByText(name, { exact: true }) })
const pages = ['Recurring', 'Subscriptions', 'Bills', 'Notifications', 'Tags', 'Import CSV', 'Export CSV', 'Reports']
const settledByPage = new WeakMap()
test.use({ actionTimeout: 8000 })

async function navigate(page, name) {
  await settledByPage.get(page)?.()
  if (page.viewportSize().width <= 860) await button(page, 'Open menu').click()
  const link = page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name, exact: true })
  const href = await link.getAttribute('href')
  await link.click()
  await expect(page).toHaveURL(href)
  await expect(page.getByRole('main').locator('h1')).toBeVisible()
  await expect(page.locator('main .skeleton')).toHaveCount(0)
}

async function start(page, name) {
  await signIn(page, ...await registerVerified(page, name))
  await expect(metric(page, 'Total balance')).toContainText('₹0.00')
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text())
  })
  const pending = new Set()
  page.on('request', req => {
    if (req.url().startsWith(api) && req.method() === 'GET') pending.add(req)
  })
  page.on('requestfinished', req => pending.delete(req))
  page.on('requestfailed', req => {
    pending.delete(req)
    if (!req.url().startsWith(api)) return
    const failure = req.failure()?.errorText || 'unknown'
    // Ignore browser-side cancellations (navigation/query abort), not transport/server failures.
    if (failure === 'net::ERR_ABORTED') return
    errors.push(`${new URL(req.url()).pathname}: ${failure}`)
  })
  page.on('response', res => {
    if (res.url().startsWith(api) && !res.ok()) errors.push(`${new URL(res.url()).pathname}: ${res.status()}`)
  })
  settledByPage.set(page, () => expect.poll(() => pending.size).toBe(0))
  return errors
}

async function account(page, name = 'Bank', type = 'SAVINGS', value = '10000') {
  await button(page, 'Add account').click()
  const form = page.getByRole('region', { name: 'New account' })
  await field(form, 'Name').fill(name)
  await combo(form, 'Type').selectOption(type)
  await field(form, 'Opening balance').fill(value)
  const response = page.waitForResponse(r => r.url() === `${api}/accounts` && r.status() === 201)
  await button(form, 'Create account').click()
  await expect(form).toHaveCount(0)
  return (await (await response).json()).id
}

async function create(page, kind, name, amount, category) {
  await button(page, `Add ${kind}`).click()
  const form = page.getByRole('region', { name: `New ${kind}` })
  await field(form, kind === 'subscription' ? 'Name' : 'Title').fill(name)
  await field(form, 'Amount').fill(amount)
  if (kind === 'schedule') await combo(form, 'Type').selectOption('INCOME')
  await combo(form, 'Account').selectOption({ label: 'Bank (INR)' })
  await combo(form, 'Category').selectOption({ label: category })
  await button(form, `Save ${kind}`).click()
  await expect(form).toHaveCount(0)
}

async function confirmAction(page, scope, name) {
  page.once('dialog', dialog => dialog.accept())
  await button(scope, name).click()
}

async function download(page, label) {
  const event = page.waitForEvent('download', { timeout: 10000 })
  await button(page, label).click()
  const file = await event
  const data = readFileSync(await file.path())
  expect(file.suggestedFilename()).toMatch(/^fintrack-[a-z-]+\.(pdf|csv)$/)
  await file.delete()
  return data
}

test('Step 6 · planned, posted and replayed payments reconcile with the dashboard and analytics', async ({ page }) => {
  test.setTimeout(90000)
  const errors = await start(page, 'Plan Reader')
  await navigate(page, 'Accounts')
  const bank = await account(page)
  const wallet = await account(page, 'Wallet', 'WALLET', '0')
  await navigate(page, 'Income')
  await create(page, 'transaction', 'Pay', '25000', 'Salary')
  await navigate(page, 'Expenses')
  await create(page, 'transaction', 'Housing', '8000', 'Rent')
  await navigate(page, 'Transfers')
  await combo(page, 'From account').selectOption(bank)
  await combo(page, 'To account').selectOption(wallet)
  await field(page, 'Amount').fill('5000')
  await button(page, 'Transfer money').click()
  await expect(page.getByRole('table', { name: 'Transfers' }).locator('tbody tr')).toHaveCount(1)
  await navigate(page, 'Recurring')
  await create(page, 'schedule', 'Extra salary', '5000', 'Salary')
  await button(page, 'Pause').click()
  await button(page, 'Resume').click()
  await button(page, 'Dates & history').click()
  await expect(page.getByText('Next dates')).toBeVisible()
  await expect(page.getByText('No occurrences recorded yet.')).toBeVisible()
  await navigate(page, 'Subscriptions')
  await create(page, 'subscription', 'Streaming', '500', 'Subscriptions')
  await expect(metric(page, 'Annual equivalent')).toContainText('₹6,000.00')
  await navigate(page, 'Bills')
  await create(page, 'bill', 'Utilities', '1000', 'Rent')
  await button(page, 'Calendar').click()
  await expect(page.locator('.bill-calendar button[aria-current] strong')).toHaveText('1')
  await navigate(page, 'Dashboard')
  await expect(metric(page, 'Total balance')).toContainText('₹27,000.00')
  await expect(metric(page, 'Net savings')).toContainText('68.00%')
  await expect(page.getByRole('table', { name: 'Account balances' })).toContainText('₹22,000.00')
  await expect(page.getByRole('table', { name: 'Account balances' })).toContainText('₹5,000.00')
  await navigate(page, 'Notifications')
  await button(page, 'Check reminders').click()
  await expect(page.locator('main article')).toHaveCount(3)
  await button(page, 'Open notifications, 3 unread').click()
  await expect(page.locator('#notification-list')).toContainText('Utilities')
  await page.keyboard.press('Escape')
  await expect(button(page, 'Open notifications, 3 unread')).toBeFocused()
  await button(page, 'Mark all read').click()
  await expect(button(page, 'Open notifications, 0 unread')).toBeVisible()
  await button(page, 'Mark unread').first().click()
  await expect(button(page, 'Open notifications, 1 unread')).toBeVisible()
  await field(page, 'Unread only').check()
  await expect(page.locator('main article')).toHaveCount(1)
  await settledByPage.get(page)()
  await page.reload()
  await expect(field(page, 'Unread only')).toBeChecked()
  await expect(page.locator('main article')).toHaveCount(1)
  await field(page, 'Unread only').uncheck()
  await expect(page.locator('main article')).toHaveCount(3)
  await button(page, 'Dismiss').first().click()
  await expect(page.locator('main article')).toHaveCount(2)
  for (const [section, name, action] of [['Recurring', 'Extra salary', 'Process now'],
    ['Subscriptions', 'Streaming', 'Record payment'], ['Bills', 'Utilities', 'Pay bill']]) {
    await navigate(page, section)
    const payment = page.waitForResponse(r => r.request().method() === 'POST' && /\/(occurrences|pay)$/.test(r.url()))
    await confirmAction(page, article(page, name), action)
    const posted = await payment
    expect(posted.status()).toBe(200)
    const replay = await page.request.post(posted.url(), {
      headers: { Origin: new URL(page.url()).origin, 'X-FinTrack-CSRF': '1',
        Authorization: await posted.request().headerValue('authorization') },
      data: posted.request().postData() ? posted.request().postDataJSON() : undefined,
    })
    expect(replay.status()).toBe(200)
    expect(await replay.json()).toEqual(await posted.json())
    await expect(button(article(page, name), action)).toHaveCount(0)
  }
  await expect(page.getByRole('link', { name: 'View payment' })).toBeVisible()
  await navigate(page, 'Dashboard')
  await expect(metric(page, 'Total balance')).toContainText('₹30,500.00')
  await expect(metric(page, 'Monthly income')).toContainText('₹30,000.00')
  await expect(metric(page, 'Monthly expenses')).toContainText('₹9,500.00')
  await expect(metric(page, 'Net savings')).toContainText('₹20,500.00')
  await expect(metric(page, 'Net savings')).toContainText('68.33%')
  await navigate(page, 'Analytics')
  await expect(metric(page, 'Savings rate')).toContainText('68.33%')
  await expect(metric(page, 'Total balance')).toContainText('₹30,500.00')
  await navigate(page, 'Reports')
  expect((await download(page, 'Download PDF')).subarray(0, 5).toString()).toBe('%PDF-')
  await navigate(page, 'Export CSV')
  const csv = (await download(page, 'Download CSV')).toString()
  for (const source of ['RECURRING', 'SUBSCRIPTION', 'BILL']) expect(csv).toContain(`,${source},ACTIVE`)
  expect(csv.trim().split('\n')).toHaveLength(7)
  expect(errors).toEqual([])
})

test('Step 6 · mapped CSV review, history, assignments, bulk actions, void and downloads', async ({ page }) => {
  const errors = await start(page, 'Import Reader')
  await navigate(page, 'Accounts')
  await account(page)
  await navigate(page, 'Tags')
  await button(page, 'Add tag').click()
  await field(page, 'Tag name').fill('Work')
  await button(page, 'Save tag').click()
  await expect(page.getByRole('table', { name: 'Tags' })).toContainText('Work')
  await navigate(page, 'Import CSV')
  const header = (await download(page, 'Download template')).toString().trim().replace('date', 'When')
  const line = '2026-01-10,EXPENSE,23.45,INR,"Lunch, meeting",Old,Rent,,'
  const file = Buffer.from(`\uFEFF${header}\n${line}\n${line}\n${line.replace('23.45', '-5')}\n`)
  await field(page, 'CSV file').setInputFiles({ name: 'records.csv', mimeType: 'text/csv', buffer: file })
  await button(page, 'Preview CSV').click()
  await combo(page, 'Column: date').selectOption('When')
  await button(page, 'Update preview').click()
  await combo(page, 'account: Old').selectOption({ label: 'Bank · INR' })
  await button(page, 'Update preview').click()
  await expect(page.getByText('POSSIBLE', { exact: true })).toBeVisible()
  expect((await download(page, 'Download review CSV')).toString()).toContain('POSSIBLE')
  await expect(button(page, 'Confirm import (1)')).toBeDisabled()
  await combo(page, 'Decision for row 3').selectOption('skip')
  await confirmAction(page, page, 'Confirm import (1)')
  await expect(page.getByText('records.csv: 1 imported · 2 skipped')).toBeVisible()
  const results = page.getByRole('table', { name: 'Import history' }).getByRole('row').filter({ hasText: 'CONFIRMED' })
  const saved = page.waitForEvent('download')
  await button(results, 'Row results').click()
  const review = await saved
  const outcomes = readFileSync(await review.path(), 'utf8')
  expect(outcomes).toContain('3,DUPLICATE')
  expect(outcomes).toContain('4,FAILED')
  expect(outcomes).not.toContain('Lunch')
  await review.delete()
  await navigate(page, 'Transactions')
  await field(page, 'Select Lunch, meeting').check()
  await combo(page, 'Bulk action').selectOption('add')
  await field(page, 'Work').check()
  await confirmAction(page, page, 'Apply to selection')
  await expect(page.locator('.bulk-actions')).toHaveCount(0)
  await combo(page, 'Tag filter').selectOption({ label: 'Work' })
  await combo(page, 'Source').selectOption('IMPORT')
  await button(page, 'Apply filters').click()
  await expect(page).toHaveURL(/source=IMPORT/)
  await page.reload()
  await field(page, 'Select Lunch, meeting').check()
  expect((await download(page, 'Export selected')).toString()).toContain('Work')
  await combo(page, 'Bulk action').selectOption('void')
  await confirmAction(page, page, 'Apply to selection')
  await expect(page.getByText(/No transactions found/)).toBeVisible()
  await field(page, 'Voided only').check()
  await button(page, 'Apply filters').click()
  await expect(page.getByText('Voided', { exact: true })).toBeVisible()
  await navigate(page, 'Tags')
  await button(page, 'Archive').click()
  await expect(button(page, 'Restore')).toBeVisible()
  expect(errors).toEqual([])
})

for (const [section, kind, label] of [
  ['Recurring', 'schedule', 'Title'], ['Subscriptions', 'subscription', 'Name'], ['Bills', 'bill', 'Title'],
]) {
  test(`${section}: edit, filter, reload and cancel without posting`, async ({ page }) => {
    const errors = await start(page, `${section} Reader`)
    await navigate(page, 'Accounts')
    await account(page)
    await navigate(page, section)
    await create(page, kind, 'Original', '123.45', kind === 'schedule' ? 'Salary' : 'Rent')
    await button(article(page, 'Original'), 'Edit').click()
    const form = page.getByRole('region', { name: `Edit ${kind}` })
    const day = await field(form, kind === 'bill' ? 'Due date' : 'Start date').inputValue()
    await field(form, label).fill('Revised')
    await field(form, 'Amount').fill('456.78')
    await field(form, 'Notes').fill('Check after reload')
    if (kind === 'bill') {
      await combo(form, 'Bill type').selectOption('RENT')
      await field(form, 'Reminder days before due date').fill('5,1,0')
    } else {
      await combo(form, kind === 'schedule' ? 'Frequency' : 'Billing cycle').selectOption('QUARTERLY')
      await field(form, 'Reminder days before').fill('2')
    }
    await button(form, `Save ${kind}`).click()
    await expect(form).toHaveCount(0)
    const item = article(page, 'Revised')
    await expect(item).toContainText('₹456.78')
    if (kind === 'subscription') await expect(metric(page, 'Annual equivalent')).toContainText('₹1,827.12')
    await field(page, `Search ${section.toLowerCase()}`).fill('Discard this draft')
    await button(page, 'Clear').click()
    await expect(field(page, `Search ${section.toLowerCase()}`)).toHaveValue('')
    await field(page, `Search ${section.toLowerCase()}`).fill('Revis')
    await combo(page, 'Status').selectOption(kind === 'bill' ? 'DUE_TODAY' : 'ACTIVE')
    await combo(page, 'Sort by').selectOption('amount')
    await combo(page, 'Order').selectOption('desc')
    await field(page, 'From').fill(day)
    await field(page, 'To').fill(day)
    await button(page, 'Apply').click()
    await expect(page).toHaveURL(/sort=amount&order=desc/)
    await expect(item).toBeVisible()
    await settledByPage.get(page)()
    await page.reload()
    await expect(item).toContainText('Check after reload')
    await expect(field(page, 'From')).toHaveValue(day)
    await combo(page, 'Status').selectOption('CANCELLED')
    await button(page, 'Apply').click()
    await expect(page.getByText(/No matching plans/)).toBeVisible()
    await button(page, 'Clear').click()
    await expect(item).toBeVisible()
    if (kind === 'bill') {
      await button(page, 'Calendar').click()
      const current = page.locator('.bill-calendar button[aria-current]')
      await expect(current.locator('strong')).toHaveText('1')
      await current.click()
      await expect(field(page, 'To')).toHaveValue(day)
      await expect(item).toBeVisible()
      await current.click()
      await expect(field(page, 'To')).toHaveValue('')
    } else {
      await button(item, 'Pause').click()
      await expect(item).toContainText('PAUSED')
      await button(item, 'Resume').click()
      await confirmAction(page, item, 'Skip next')
      await button(item, 'Dates & history').click()
      await expect(item).toContainText(`${day} · SKIPPED`)
      await expect(item.getByRole('link', { name: 'View transaction' })).toHaveCount(0)
    }
    const cancel = kind === 'bill' ? 'Cancel bill' : 'Cancel schedule'
    page.once('dialog', dialog => dialog.dismiss())
    await button(item, cancel).click()
    await expect(button(item, 'Edit')).toBeEnabled()
    await confirmAction(page, item, cancel)
    await expect(item).toContainText('CANCELLED')
    await expect(button(item, 'Edit')).toHaveCount(0)
    await navigate(page, 'Transactions')
    await expect(page.getByText(/No transactions found/)).toBeVisible()
    await navigate(page, 'Dashboard')
    await expect(metric(page, 'Total balance')).toContainText('₹10,000.00')
    expect(errors).toEqual([])
  })
}

test('tags: rename, restore, assign, follow usage, remove and delete unused', async ({ page }) => {
  const errors = await start(page, 'Tags Reader')
  await navigate(page, 'Accounts')
  await account(page)
  await navigate(page, 'Expenses')
  await create(page, 'transaction', 'Lease', '321.09', 'Rent')
  await navigate(page, 'Tags')
  await button(page, 'Add tag').click()
  await field(page, 'Tag name').fill('Moving')
  await button(page, 'Save tag').click()
  await button(page, 'Edit').click()
  await field(page, 'Tag name').fill('Housing')
  await field(page, 'Color').fill('#306090')
  await button(page, 'Save tag').click()
  const tags = page.getByRole('table', { name: 'Tags' })
  await expect(tags).toContainText('Housing')
  await button(tags, 'Archive').click()
  await button(tags, 'Restore').click()
  await expect(tags).toContainText('Active')
  await navigate(page, 'Expenses')
  await page.getByRole('link', { name: 'Lease' }).click()
  await field(page, 'Housing').check()
  await button(page, 'Save tags').click()
  await expect(button(page, 'Save tags')).toBeEnabled()
  await settledByPage.get(page)()
  await page.reload()
  await expect(field(page, 'Housing')).toBeChecked()
  await page.getByRole('link', { name: 'Manage tags' }).click()
  await expect(button(tags, 'Delete')).toHaveCount(0)
  await tags.getByRole('link', { name: /1 entr/ }).click()
  await expect(combo(page, 'Tag filter').locator('option:checked')).toHaveText('Housing')
  await expect(field(page, 'Include voided')).toBeChecked()
  expect((await download(page, 'Export matches')).toString()).toContain('Housing')
  await field(page, 'Select Lease').check()
  await button(page, 'Clear selection').click()
  await expect(field(page, 'Select Lease')).not.toBeChecked()
  await field(page, 'Select Lease').check()
  await combo(page, 'New category').selectOption({ label: 'Utilities' })
  await confirmAction(page, page, 'Apply to selection')
  await expect(page.getByRole('row').filter({ hasText: 'Lease' })).toContainText('Utilities')
  await expect(field(page, 'Select Lease')).not.toBeChecked()
  await field(page, 'Select Lease').check()
  await combo(page, 'Bulk action').selectOption('remove')
  await field(page, 'Housing').check()
  await confirmAction(page, page, 'Apply to selection')
  await expect(page.getByText(/No transactions found/)).toBeVisible()
  await navigate(page, 'Tags')
  await confirmAction(page, tags, 'Delete')
  await expect(page.getByText(/Create a tag, then assign/)).toBeVisible()
  await navigate(page, 'Dashboard')
  await expect(metric(page, 'Total balance')).toContainText('₹9,678.91')
  expect(errors).toEqual([])
})

test('Step 6 · responsive routes, keyboard, themes, accessibility and session expiry', async ({ page }) => {
  test.setTimeout(150000)
  const errors = await start(page, 'Layout Reader')
  await navigate(page, 'Accounts')
  await account(page)
  for (const width of [360, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    if (width === 1024) {
      await button(page, 'Light mode').click()
      await expect(page.locator('.workspace')).toHaveClass(/theme-light/)
    }
    for (const section of pages) {
      await navigate(page, section)
      const label = { Recurring: 'schedule', Subscriptions: 'subscription', Bills: 'bill', Tags: 'tag' }[section]
      if (label) {
        if (section === 'Bills') await button(page, 'Calendar').click()
        await button(page, `Add ${label}`).click()
        await expect(page.locator('main form input').first()).toBeFocused()
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth), `${section} ${width}`).toBeLessThanOrEqual(width)
      const clipped = await page.locator('main :is(.panel,.table-wrap,.stat-card,input,select,button,textarea)').evaluateAll(nodes =>
        nodes.filter(n => n.getBoundingClientRect().right > innerWidth + 1 || n.getBoundingClientRect().left < -1 ||
          (n.scrollWidth > n.clientWidth + 1 && !['hidden', 'clip'].includes(getComputedStyle(n).overflowX))).map(n => n.outerHTML.slice(0, 100)))
      expect(clipped, `${section} ${width}`).toEqual([])
      if (width === 360 || width === 1440) {
        const result = await new AxeBuilder({ page }).analyze()
        expect(result.violations.map(v => [v.id, v.nodes.map(n => n.target)]), `${section} ${width}`).toEqual([])
      }
      if (label) {
        await page.keyboard.press('Escape')
        await expect(button(page, `Add ${label}`)).toBeFocused()
      }
    }
  }
  expect(errors).toEqual([])
  const logout = await page.request.post(`${api}/auth/logout`, { headers: { Origin: new URL(page.url()).origin, 'X-FinTrack-CSRF': '1' } })
  expect(logout.status()).toBe(204)
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await expect(page).toHaveURL('/login')
  await expect(page.getByText(/Your session ended/)).toBeVisible()
  for (const path of ['recurring', 'subscriptions', 'bills', 'notifications', 'tags', 'imports', 'exports', 'reports']) {
    await page.goto(`/${path}`)
    await expect(page).toHaveURL('/login')
    await expect(page.locator('.workspace')).toHaveCount(0)
  }
})
