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
  // A cached inbox can already show rows while refreshing. Changing its filter
  // before that read completes cancels the unfiltered request.
  await expect(page.locator('main [aria-busy=true]')).toHaveCount(0)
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

async function session(page, user) {
  const login = page.waitForResponse(r => r.url() === `${api}/auth/login` && r.ok())
  await signIn(page, ...user)
  await ready(page)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', msg => {
    if (['warning', 'error'].includes(msg.type())) errors.push(msg.text())
  })
  page.on('requestfailed', request => {
    if (request.url().startsWith(api)) {
      const url = new URL(request.url())
      const view = new URL(page.url())
      errors.push([url.pathname, request.failure().errorText, request.method(),
        url.searchParams.get('kind') || (url.searchParams.has('unread_only') ? 'bell' : 'unfiltered'),
        view.pathname, view.searchParams.get('kind')])
    }
  })
  page.on('response', res => {
    if (res.url().startsWith(api) && !res.ok()) errors.push([new URL(res.url()).pathname, res.status()])
  })
  const headers = { Authorization: `Bearer ${(await (await login).json()).access_token}`,
    Origin: new URL(page.url()).origin, 'X-FinTrack-CSRF': '1' }
  // Seed only the browser harness' fresh verified account, through real authenticated endpoints.
  async function request(path, data, method = data ? 'POST' : 'GET') {
    const response = await page.request.fetch(`${api}/${path}`, { headers, method, data })
    expect(response.ok(), `${path} ${response.status()}`).toBe(true)
    expect(response.headers()['cache-control']).toBe('no-store')
    return response.json()
  }
  const { today } = await request('finance/settings')
  return { today, request, errors }
}

async function start(page, name) {
  const { today, request, errors } = await session(page, await registerVerified(page, name))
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

async function saveAlerts(page, enabled) {
  await field(page, 'Budget alerts').setChecked(enabled)
  const saved = page.waitForResponse(r => r.url() === `${api}/notifications/preferences` && r.request().method() === 'PUT')
  await button(page, 'Save preferences').click()
  const response = await saved
  expect(response.status()).toBe(200)
  expect(await response.json()).toMatchObject({ budget_alerts_enabled: enabled })
  await expect(button(page, 'Save preferences')).toBeEnabled()
}

async function checkReminders(page, updated) {
  const generated = page.waitForResponse(r => r.url() === `${api}/notifications/generate` && r.request().method() === 'POST')
  await button(page, 'Check reminders').click()
  const response = await generated
  expect(response.status()).toBe(200)
  expect(await response.json()).toEqual({ updated })
  await expect(button(page, 'Check reminders')).toBeEnabled()
}

async function selectInbox(page, kind) {
  // React Router may commit the new filter after selectOption resolves.
  // Hold just its first read, then continue to the real authenticated API.
  const matches = url => url.pathname === '/api/v1/notifications' && url.searchParams.get('kind') === kind
  const gate = Promise.withResolvers()
  await page.route(matches, async route => {
    await gate.promise
    await route.continue()
  }, { times: 1 })
  const response = page.waitForResponse(r => matches(new URL(r.url())))
  try {
    await combo(page, 'Notification type').selectOption(kind)
    await expect(page.locator('main section[aria-busy=true]')).toBeVisible()
    await expect(button(page, 'Check reminders')).toBeDisabled()
    await expect(button(page, 'Mark all read')).toBeDisabled()
  } finally {
    gate.resolve()
  }
  const inbox = await response
  expect(inbox.status()).toBe(200)
  expect(inbox.headers()['cache-control']).toBe('no-store')
  expect(await inbox.finished()).toBeNull()
  await expect(button(page, 'Check reminders')).toBeEnabled()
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
  const { request, errors, bank, today } = await start(page, 'Planning Reader')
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
  expect(errors).toEqual([])
  await page.getByText('Reminder preferences').click()
  await saveAlerts(page, false)
  await expect(page.getByText('Preferences saved.')).toBeVisible()
  await checkReminders(page, 0)
  await expect(page.getByText('Inbox updated.')).toBeVisible()
  await expect(page.getByRole('article')).toHaveCount(0)
  await saveAlerts(page, true)
  await selectInbox(page, 'BUDGET_ALERT')
  expect(errors).toEqual([])
  for (const updated of [2, 0]) {
    await checkReminders(page, updated)
    await expect(page.getByRole('article')).toHaveCount(2)
    expect(errors).toEqual([])
  }
  const note = page.getByRole('article').filter({ hasText: 'Budget reached 100%' })
  await button(note, 'Mark read').click()
  await expect(button(note, 'Mark unread')).toBeVisible()
  await ready(page)
  expect(errors).toEqual([])
  await note.getByRole('link', { name: 'View details' }).click()
  await expect(page.getByRole('heading', { name: 'Period history' })).toBeVisible()
  await ready(page)
  await button(budget, 'Archive').click()
  await submit(page, 'Archive')
  await button(page, 'Back to list').click()
  await ready(page)
  await field(page, 'Show archived').check()
  await button(budget, 'Restore').click()
  await submit(page, 'Restore')
  await navigate(page, 'Savings Goals')
  expect(errors).toEqual([])
  await expect(page).toHaveTitle('Savings goals | FinTrack AI')
  await expect(page.getByText(/No goals yet/)).toBeVisible()
  await button(page, 'Add goal').click()
  await field(form, 'Title').fill('Emergency fund')
  await field(form, 'Target amount').fill('500')
  await field(form, 'Target date').fill(today)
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
  await expect(summary).toContainText('Active budgets: 1')
  await expect(summary).toContainText('Active goals: 1')
  await expect(summary).toContainText('Spending change: ₹9,500.00')
  await expect(summary.locator('time')).toHaveAttribute('datetime', today)
  await expect(summary).toContainText('Savings target reached')
  await expect(summary).toContainText('Budget reached 90%')
  await expect(summary.locator('.recharts-surface')).toHaveCount(2)
  await navigate(page, 'Analytics')
  await expect(metric(page, 'Savings rate')).toContainText('68.33%')
  await expect(metric(page, 'Net worth')).toContainText('₹30,500.00')
  await expect(summary.locator('.recharts-surface')).toHaveCount(4)
  for (const [title, values] of [
    ['Limits and spending', ['Household', '₹9,500.00']],
    ['Category allocations vs spending', ['Rent', '₹8,000.00', '₹8,500.00']],
    ['Active savings targets', ['Emergency fund', '₹449.95']],
    ['Contributions over six months', ['₹500.00', '₹50.05']],
  ]) {
    await summary.getByText(`View ${title.toLowerCase()} data`).click()
    const table = summary.getByRole('table', { name: title })
    for (const value of values) await expect(table).toContainText(value)
  }
  const target = summary.getByRole('link', { name: 'Emergency fund', exact: true })
  await expect(summary.getByRole('link', { name: /Savings target reached/ })).toHaveAttribute('href', await target.getAttribute('href'))
  await expect(target).toBeVisible()
  await target.click()
  await expect(page.getByRole('heading', { name: 'Goal details' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Contribution history' })).toContainText('Set aside')
  await ready(page)
  await navigate(page, 'Notifications')
  await expect(page.getByRole('article')).toHaveCount(3)
  await selectInbox(page, 'GOAL_ACHIEVEMENT')
  await expect(page.getByRole('article')).toHaveCount(1)
  await expect(page.getByRole('article')).toContainText('Savings target reached')
  await page.getByRole('link', { name: 'View details' }).click()
  await expect(page.getByRole('heading', { name: 'Goal details' })).toBeVisible()
  await ready(page)
  expect(errors).toEqual([])
})

test('Step 7 · another verified owner cannot read private plans through saved links', async ({ page, browser }) => {
  test.setTimeout(75000)
  const { request, today, errors } = await start(page, 'Original Reader')
  const budget = await request('budgets', { name: 'Private budget', period_type: 'CUSTOM',
    start_date: today, end_date: today, amount: '12.34' })
  const goal = await request('goals', { title: 'Private goal', target_amount: '99.90' })
  const other = await browser.newPage({ baseURL: new URL(page.url()).origin })
  try {
    const second = await session(other, await registerVerified(other, 'Separate Reader'))
    for (const [path, item] of [['budgets', budget], ['goals', goal]]) {
      expect(await second.request(path)).toEqual([])
      const response = other.waitForResponse(r => r.url() === `${api}/${path}/${item.id}`)
      await other.goto(`/${path}?id=${item.id}`)
      expect((await response).status()).toBe(404)
      expect((await response).headers()['cache-control']).toBe('no-store')
      await expect(other.getByRole('alert')).toContainText('Record not found')
      await expect(other.getByText(/Private budget|Private goal/)).toHaveCount(0)
      await ready(other)
    }
    expect(second.errors.filter(Array.isArray)).toEqual([
      [`/api/v1/budgets/${budget.id}`, 404], [`/api/v1/goals/${goal.id}`, 404],
    ])
    expect(second.errors.filter(e => typeof e === 'string' && !e.includes('404'))).toEqual([])
  } finally {
    await other.close()
  }
  expect(errors).toEqual([])
})

test('Step 7 · rendered planning views with 10,000 ledger entries', async ({ page }) => {
  test.setTimeout(120000)
  const reads = new Set()
  page.on('request', r => {
    if (r.url().startsWith(api) && r.method() === 'GET') reads.add(r)
  })
  page.on('requestfinished', r => reads.delete(r))
  page.on('requestfailed', r => reads.delete(r))
  const settled = () => expect.poll(() => [...reads].map(r => new URL(r.url()).pathname)).toEqual([])
  await page.goto('/login')
  const { request, today, errors } = await session(page,
    [process.env.FINTRACK_SAMPLE_EMAIL, process.env.FINTRACK_SAMPLE_PASSWORD, 'Test Reader'])
  const [bank] = await request('accounts')
  const categories = await request('categories')
  const rent = categories.find(item => item.name === 'Rent')
  const start = new Date(`${today}T00:00:00Z`)
  start.setUTCDate(start.getUTCDate() - 29)
  const draft = { name: 'Spending plan', amount: '10000', period_type: 'CUSTOM',
    start_date: start.toISOString().slice(0, 10), end_date: today }
  const plan = await request('budgets', draft)
  await request(`budgets/${plan.id}/allocations`, { allocations: [{ category_id: rent.id, amount: '3000' }] }, 'PUT')
  for (const name of ['Rent', 'Food and Dining']) {
    await request('budgets', { ...draft, name, category_id: categories.find(c => c.name === name).id })
  }
  for (let i = 0; i < 10; i++) {
    const goal = await request('goals', { title: `Trip ${i}`, target_amount: '100.50' })
    await request(`goals/${goal.id}/contributions`, { account_id: bank.id, amount: '50.25',
      contribution_date: today, idempotency_key: randomUUID() })
  }
  expect(await request('finance/summary')).toMatchObject({ transaction_count: 10000, net_worth: '7500.00' })
  await page.reload()
  await ready(page)
  await settled()
  const views = { Budgets: [], 'Savings Goals': [], Analytics: [], Dashboard: [] }
  const summary = page.getByRole('region', { name: 'Current financial plans' })
  for (let pass = 0; pass <= 20; pass++) {
    for (const [view, samples] of Object.entries(views)) {
      const link = page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: view, exact: true })
      await link.evaluate(node => node.addEventListener('click', () => performance.mark('plan-start'), { once: true }))
      await navigate(page, view)
      if (view === 'Budgets') {
        await expect(metric(page, 'Spent')).toContainText('₹2,500.00')
        await expect(page.getByRole('article')).toHaveCount(3)
      } else if (view === 'Savings Goals') {
        await expect(metric(page, 'Saved')).toContainText('₹502.50')
        await expect(page.getByRole('article')).toHaveCount(10)
      } else {
        await expect(summary).toContainText('₹2,500.00 spent')
        await expect(summary).toContainText('₹502.50 saved')
        await expect(summary.locator('.recharts-surface')).toHaveCount(view === 'Analytics' ? 4 : 2)
      }
      const elapsed = await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() =>
        requestAnimationFrame(() => resolve(performance.measure('render', 'plan-start').duration)))))
      if (pass) samples.push(elapsed)
      // Cached charts can be visible before a stale background read finishes.
      // Finish that read outside the time-to-visible sample before leaving its route.
      await settled()
    }
  }
  for (const [name, samples] of Object.entries(views)) {
    samples.sort((a, b) => a - b)
    console.log(name, '20 warm navigations · median / p95 ms', ((samples[9] + samples[10]) / 2).toFixed(1), samples[18].toFixed(1))
  }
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
  test(`Step 7 · ${theme} theme, seven widths, dialogs, charts, focus and Axe`, async ({ page }) => {
    test.setTimeout(300000)
    const { bank, request, errors, today, cats } = await start(page, `Layout ${theme}`)
    const b = await request('budgets', { name: 'Home', period_type: 'CUSTOM', start_date: today, end_date: today, amount: '9000' })
    await request(`budgets/${b.id}/allocations`, { allocations: [{ category_id: cats.Rent, amount: '8000' }] }, 'PUT')
    const g = await request('goals', { title: 'College', target_amount: '20000', target_date: today, linked_account_id: bank.id })
    await request(`goals/${g.id}/contributions`, { account_id: bank.id, amount: '1000', contribution_date: today, idempotency_key: randomUUID() })
    if (theme === 'light') {
      await button(page, 'Light mode').click()
      await expect(button(page, 'Dark mode')).toBeEnabled()
    }
    await expect(page.locator('.workspace')).toHaveClass(new RegExp(`theme-${theme}`))
    for (const width of [320, 360, 375, 390, 768, 1024, 1440]) {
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
        await expect(dialog(page).locator(':focus')).toHaveCSS('outline-style', 'solid')
        if (section === 'Budgets') {
          await field(dialog(page), 'Name').fill('Check')
          await field(dialog(page), 'Amount').fill('10')
          await field(dialog(page), 'Alert thresholds (%)').fill('10,10')
          await button(dialog(page), 'Create budget').click()
          await expect(dialog(page).getByRole('alert')).toContainText('distinct')
        }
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
        await page.locator('main .plot-table summary').first().click()
        await expect(page.locator('main .plot-table table').first()).toBeVisible()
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
      for (const view of ['Dashboard', 'Analytics']) {
        await navigate(page, view)
        const summary = page.getByRole('region', { name: 'Current financial plans' })
        await expect(summary).toContainText('Over budget: 1')
        await expect(summary.locator('.recharts-surface')).toHaveCount(view === 'Analytics' ? 4 : 2)
        await summary.getByText('View contributions over six months data').click()
        await expect(summary.getByRole('table', { name: 'Contributions over six months' })).toContainText('₹1,000.00')
        await accessible(page, `${view} ${theme} ${width}`)
      }
    }
    expect(errors).toEqual([])
  })
}
