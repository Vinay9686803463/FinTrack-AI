import { randomUUID } from 'node:crypto'
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const combo = (scope, name) => scope.getByRole('combobox', { name, exact: true })
const field = (scope, name) => scope.getByLabel(name, { exact: true })
const article = (page, name) => page.getByRole('article', { name, exact: true })
const dialog = page => page.getByRole('dialog')
const metric = (page, name) => page.locator('.stat-card').filter({ has: page.getByText(name, { exact: true }) })
test.use({ actionTimeout: 10000 })

async function ready(page) {
  await expect(page.locator('main h1')).toBeVisible()
  await expect(page.locator('main .skeleton')).toHaveCount(0)
}

async function navigate(page, name) {
  if (page.viewportSize().width <= 860) await button(page, 'Open menu').click()
  const nav = page.getByRole('navigation', { name: 'Workspace' })
  const link = nav.getByRole('link', { name, exact: true })
  const path = await link.getAttribute('href')
  await link.click()
  await expect(page).toHaveURL(path)
  await expect(page.locator('main h1')).toHaveText(name === 'Dashboard' ? /^Welcome, / : new RegExp(`^${name}$`, 'i'))
  await ready(page)
}

async function start(page, name) {
  const user = await registerVerified(page, name)
  const login = page.waitForResponse(r => r.url() === `${api}/auth/login` && r.ok())
  await signIn(page, ...user)
  await ready(page)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', msg => {
    if (['warning', 'error'].includes(msg.type())) errors.push(msg.text())
  })
  page.on('requestfailed', request => {
    if (request.url().startsWith(api)) errors.push([new URL(request.url()).pathname, request.failure().errorText])
  })
  page.on('response', res => {
    if (res.url().startsWith(api) && !res.ok()) errors.push([new URL(res.url()).pathname, res.status()])
  })
  const headers = { Authorization: `Bearer ${(await (await login).json()).access_token}`,
    Origin: new URL(page.url()).origin, 'X-FinTrack-CSRF': '1' }
  // Seed only the browser harness' fresh verified account, through real authenticated endpoints.
  async function request(path, data) {
    const response = await page.request.fetch(`${api}/${path}`, { headers, method: data ? 'POST' : 'GET', data })
    expect(response.ok(), `${path} ${response.status()}`).toBe(true)
    expect(response.headers()['cache-control']).toBe('no-store')
    return response.json()
  }
  const { today } = await request('finance/settings')
  const bank = await request('accounts', { name: 'Savings', account_type: 'BANK', opening_balance: '10000' })
  const cash = await request('accounts', { name: 'Cash', account_type: 'CASH' })
  const cats = Object.fromEntries((await request('categories')).map(c => [c.name, c.id]))
  for (const [kind, category, amount] of [['INCOME', 'Salary', '25000'], ['INCOME', 'Salary', '5000'],
    ['EXPENSE', 'Rent', '8000'], ['EXPENSE', 'Food and Dining', '1000'], ['EXPENSE', 'Rent', '500']]) {
    await request('transactions', { transaction_type: kind, category_id: cats[category], amount,
      account_id: bank.id, title: `${category} ${amount}`, transaction_date: today })
  }
  await request('transfers', { source_account_id: bank.id, destination_account_id: cash.id,
    transfer_date: today, amount: '5000', idempotency_key: randomUUID() })
  return { today, request, errors, bank, cats }
}

async function submit(page, label) {
  await button(dialog(page), label).click()
  await expect(dialog(page)).toHaveCount(0)
  await ready(page)
}

async function reconcile(page, request) {
  const summary = await request('finance/summary')
  expect(summary).toMatchObject({ total_income: '30000.00', total_expenses: '9500.00',
    net_worth: '30500.00', net_savings: '20500.00', savings_percentage: '68.33', transaction_count: 5 })
  await navigate(page, 'Dashboard')
  for (const [label, amount] of [['Monthly income', '₹30,000.00'], ['Monthly expenses', '₹9,500.00'],
    ['Total balance', '₹30,500.00'], ['Net savings', '₹20,500.00'], ['Net savings', '68.33%']]) {
    await expect(metric(page, label)).toContainText(amount)
  }
}

test('Step 7 · budgets, alerts, goals, retries and real ledger reconciliation', async ({ page }) => {
  test.setTimeout(120000)
  const { request, errors, bank } = await start(page, 'Planning Reader')
  await page.reload()
  await ready(page)
  await reconcile(page, request)
  await navigate(page, 'Budgets')
  await expect(page).toHaveTitle('Budgets | FinTrack AI')
  await expect(page.getByText(/No budgets yet/)).toBeVisible()
  await button(page, 'Add budget').click()
  const form = dialog(page)
  await field(form, 'Name').fill('Household')
  await field(form, 'Amount').fill('10000')
  await field(form, 'Alert thresholds (%)').fill('50, 50')
  await button(form, 'Create budget').click()
  await expect(form.getByRole('alert')).toContainText('distinct')
  await field(form, 'Alert thresholds (%)').fill('90,100')
  await submit(page, 'Create budget')
  await expect(metric(page, 'Spent')).toContainText('₹9,500.00')
  const budget = article(page, 'Household')
  await button(budget, 'Edit').click()
  await expect(field(form, 'Start date')).toBeDisabled()
  await field(form, 'Amount').fill('9500')
  await submit(page, 'Update budget')
  await expect(budget.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '100.00%')
  await button(budget, 'Details').click()
  await button(page, 'Manage allocations').click()
  await field(form, 'Rent').fill('8000')
  await submit(page, 'Save allocations')
  await expect(page.getByRole('table', { name: 'Category allocations' })).toContainText('-₹500.00')
  await expect(page.getByText(/Previous period \(/)).toBeVisible()
  await page.getByText('View daily spending data').click()
  await expect(page.getByRole('table', { name: 'Daily spending' })).toContainText('₹9,500.00')
  await navigate(page, 'Notifications')
  await page.getByText('Reminder preferences').click()
  await field(page, 'Budget alerts').uncheck()
  await button(page, 'Save preferences').click()
  await expect(page.getByText('Preferences saved.')).toBeVisible()
  await button(page, 'Check reminders').click()
  await expect(page.getByText('Inbox updated.')).toBeVisible()
  await expect(page.getByRole('article')).toHaveCount(0)
  await field(page, 'Budget alerts').check()
  await button(page, 'Save preferences').click()
  await expect(button(page, 'Save preferences')).toBeEnabled()
  await combo(page, 'Notification type').selectOption('BUDGET_ALERT')
  await ready(page)
  for (let pass = 0; pass < 2; pass++) {
    await button(page, 'Check reminders').click()
    await expect(button(page, 'Check reminders')).toBeEnabled()
    await expect(page.getByRole('article')).toHaveCount(2)
  }
  const note = page.getByRole('article').filter({ hasText: 'Budget reached 100%' })
  await button(note, 'Mark read').click()
  await expect(button(note, 'Mark unread')).toBeVisible()
  await note.getByRole('link', { name: 'View details' }).click()
  await expect(page.getByRole('heading', { name: 'Period history' })).toBeVisible()
  await ready(page)
  await button(budget, 'Archive').click()
  await submit(page, 'Archive')
  await button(page, 'Back to list').click()
  await field(page, 'Show archived').check()
  await button(budget, 'Restore').click()
  await submit(page, 'Restore')
  await navigate(page, 'Savings Goals')
  await expect(page).toHaveTitle('Savings goals | FinTrack AI')
  await expect(page.getByText(/No goals yet/)).toBeVisible()
  await button(page, 'Add goal').click()
  await field(form, 'Title').fill('Emergency fund')
  await field(form, 'Target amount').fill('500')
  await combo(form, 'Linked account (optional)').selectOption(bank.id)
  await submit(page, 'Create goal')
  const goal = article(page, 'Emergency fund')
  for (const action of ['Pause', 'Resume']) {
    await button(goal, action).click()
    await submit(page, action)
  }
  await button(goal, 'Contribute').click()
  await field(form, 'Amount (INR)').fill('500.00')
  await field(form, 'Notes').fill('Set aside')
  const sent = page.waitForRequest(r => r.method() === 'POST' && r.url().endsWith('/contributions'))
  await submit(page, 'Save contribution')
  const contribution = await sent
  expect(contribution.postDataJSON().idempotency_key).toBeTruthy()
  await request(contribution.url().slice(api.length + 1), contribution.postDataJSON())
  await expect(goal.getByText('Target reached')).toBeVisible()
  await button(goal, 'Withdraw').click()
  await field(form, 'Amount (INR)').fill('50.05')
  await submit(page, 'Save withdrawal')
  await expect(metric(page, 'Saved')).toContainText('₹449.95')
  await button(goal, 'Edit').click()
  await field(form, 'Target amount').fill('1000')
  await submit(page, 'Update goal')
  await button(goal, 'Details').click()
  await expect(page.getByRole('table', { name: 'Contribution history' }).locator('tbody tr')).toHaveCount(2)
  await ready(page)
  for (const action of ['Archive', 'Restore']) {
    await button(goal, action).click()
    await submit(page, action)
  }
  await reconcile(page, request)
  const summary = page.getByRole('region', { name: 'Current financial plans' })
  await expect(summary).toContainText('₹449.95 saved')
  await expect(summary).toContainText('₹9,500.00 spent')
  await navigate(page, 'Analytics')
  await expect(metric(page, 'Savings rate')).toContainText('68.33%')
  await expect(metric(page, 'Net worth')).toContainText('₹30,500.00')
  await expect(summary.locator('.recharts-surface')).toHaveCount(2)
  const target = summary.getByRole('link', { name: 'Emergency fund' })
  await expect(target).toBeVisible()
  await target.click()
  await expect(page.getByRole('heading', { name: 'Goal details' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Contribution history' })).toContainText('Set aside')
  await ready(page)
  await navigate(page, 'Notifications')
  await combo(page, 'Notification type').selectOption('GOAL_ACHIEVEMENT')
  await expect(page.getByRole('article')).toHaveCount(1)
  await expect(page.getByRole('article')).toContainText('Savings target reached')
  await page.getByRole('link', { name: 'View details' }).click()
  await expect(page.getByRole('heading', { name: 'Goal details' })).toBeVisible()
  await ready(page)
  expect(errors).toEqual([])
})

test('Step 7 · expired period rolls once; loading, failed reads, retry and private routes', async ({ page }) => {
  test.setTimeout(75000)
  const { request, today, errors } = await start(page, 'Rollover Reader')
  const previous = new Date(`${today}T00:00:00Z`)
  previous.setUTCDate(previous.getUTCDate() - 1)
  const end = previous.toISOString().slice(0, 10)
  const budget = await request('budgets', { name: 'Daily', period_type: 'CUSTOM', start_date: end, end_date: end,
    rollover_enabled: true, rollover_cap: '25.50', amount: '100' })
  await navigate(page, 'Budgets')
  await button(article(page, 'Daily'), 'Details').click()
  await ready(page)
  await button(page, 'Apply rollover').click()
  await submit(page, 'Confirm rollover')
  await request(`budgets/${budget.id}/rollover`, { period_end: end })
  await expect(page.getByText(/Carried in: ₹25.50/)).toBeVisible()
  await expect(page.getByText('Overspent', { exact: true })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Period history' }).locator('tbody tr')).toHaveCount(2)
  await expect(page.getByRole('heading', { name: 'Spending by period' })).toBeVisible()
  expect(errors).toEqual([])
  const pending = Promise.withResolvers()
  await page.route(`${api}/goals?*`, async route => {
    await pending.promise
    await route.fulfill({ status: 503, json: { error: { message: 'Temporarily unavailable.' } } })
  }, { times: 1 })
  await page.getByRole('link', { name: 'Savings Goals', exact: true }).click()
  await expect(page.getByText('Loading goals…')).toBeVisible()
  pending.resolve()
  await expect(page.getByRole('alert')).toContainText('Could not load goals')
  await expect(page.getByText(/No goals yet/)).toHaveCount(0)
  await button(page, 'Retry').click()
  await expect(page.getByText(/No goals yet/)).toBeVisible()
  expect(errors.filter(e => Array.isArray(e))).toEqual([['/api/v1/goals', 503]])
  expect(errors.filter(e => typeof e === 'string' && !e.includes('503'))).toEqual([])
  await button(page, 'Sign out').click()
  await expect(page).toHaveURL('/login')
  for (const route of ['/budgets', '/goals', `/budgets?id=${budget.id}`]) {
    await page.goto(route)
    await expect(page).toHaveURL('/login')
    await expect(page.locator('.workspace')).toHaveCount(0)
  }
})

async function accessible(page, label) {
  const overflow = await page.evaluate(() => {
    const nodes = [document.documentElement, ...document.querySelectorAll('main :is(dialog[open],.panel,.table-wrap,.stat-card,.time-canvas,input,select,button,textarea)')]
    return nodes.filter(node => node.clientWidth && (node.getBoundingClientRect().left < -1 ||
      node.getBoundingClientRect().right > innerWidth + 1 || node.scrollWidth > node.clientWidth + 1))
      .map(node => node.tagName + '.' + node.className)
  })
  expect(overflow, label).toEqual([])
  const result = await new AxeBuilder({ page }).analyze()
  expect(result.violations.map(v => [v.id, v.nodes.map(n => [n.target, n.failureSummary])]), label).toEqual([])
}

for (const theme of ['dark', 'light']) {
  test(`Step 7 · ${theme} theme, five widths, dialogs, charts, focus and Axe`, async ({ page }) => {
    test.setTimeout(300000)
    const { bank, request, errors, today } = await start(page, `Layout ${theme}`)
    const b = await request('budgets', { name: 'Home', period_type: 'CUSTOM', start_date: today, end_date: today, amount: '9000' })
    const g = await request('goals', { title: 'College', target_amount: '20000', linked_account_id: bank.id })
    await request(`goals/${g.id}/contributions`, { account_id: bank.id, amount: '1000', contribution_date: today, idempotency_key: randomUUID() })
    if (theme === 'light') {
      await button(page, 'Light mode').click()
      await expect(button(page, 'Dark mode')).toBeEnabled()
    }
    await expect(page.locator('.workspace')).toHaveClass(new RegExp(`theme-${theme}`))
    for (const width of [360, 390, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 })
      for (const [section, item, key, add, first] of [
        ['Budgets', 'Home', b.id, 'Add budget', 'Name'],
        ['Savings Goals', 'College', g.id, 'Add goal', 'Title'],
      ]) {
        const label = `${section} ${theme} ${width}`
        await navigate(page, section)
        const trigger = button(page, add)
        await expect(trigger).toBeEnabled()
        await accessible(page, `${label} list`)
        await trigger.focus()
        await expect(trigger).toBeFocused()
        await page.keyboard.press('Enter')
        await expect(field(dialog(page), first)).toBeFocused()
        await page.keyboard.press('Tab')
        await expect(dialog(page).locator(':focus')).toHaveCount(1)
        await accessible(page, `${label} form`)
        await page.keyboard.press('Escape')
        await expect(trigger).toBeFocused()
        const details = button(article(page, item), 'Details')
        await details.click()
        await expect(page).toHaveURL(new RegExp(`id=${key}$`))
        await ready(page)
        const chart = page.locator('main .time-canvas [role=application]').first()
        await expect(chart).toBeVisible()
        await chart.focus()
        await page.keyboard.press('ArrowRight')
        await expect(page.locator('main .plot-tip')).toBeVisible()
        await page.keyboard.press('Escape')
        await accessible(page, `${label} details`)
        if (section === 'Budgets') {
          await button(page, 'Manage allocations').click()
          await accessible(page, `${label} allocations`)
          await page.keyboard.press('Escape')
          await expect(button(page, 'Manage allocations')).toBeFocused()
        } else {
          await button(page, 'Contribute').click()
          await expect(combo(dialog(page), 'Account')).toBeFocused()
          await accessible(page, `${label} contribution`)
          await page.keyboard.press('Escape')
          await expect(button(page, 'Contribute')).toBeFocused()
        }
        await button(page, 'Edit').click()
        await submit(page, section === 'Budgets' ? 'Update budget' : 'Update goal')
        const toast = page.getByText(section === 'Budgets' ? 'Budget updated.' : 'Goal updated.', { exact: true })
        await expect(toast).toBeVisible()
        await expect(toast).toHaveCSS('color', 'rgb(248, 250, 252)')
        await expect(toast.locator('..')).toHaveCSS('background-color', 'rgb(17, 24, 39)')
        await expect(button(page, 'Edit')).toBeFocused()
        await button(page, 'Archive').click()
        await expect(button(dialog(page), 'Cancel')).toBeFocused()
        await accessible(page, `${label} confirmation`)
        await page.keyboard.press('Escape')
        await expect(button(page, 'Archive')).toBeFocused()
        await button(page, 'Back to list').click()
        await expect(details).toBeFocused()
      }
    }
    expect(errors).toEqual([])
  })
}
