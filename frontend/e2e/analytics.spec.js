import { expect, test } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { registerVerified, signIn } from './authHelpers.js'

const api = process.env.VITE_API_BASE_URL
test.use({ actionTimeout: 8000 })
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const link = (scope, name) => scope.getByRole('link', { name, exact: true })
const field = (scope, name) => scope.getByLabel(name, { exact: true })
const combo = (scope, name) => scope.getByRole('combobox', { name, exact: true })
const table = (page, name) => page.getByRole('table', { name, exact: true })
const row = (scope, text) => scope.getByRole('row').filter({ hasText: text })
const stat = (page, label) => page.locator('.stat-card').filter({ has: page.getByText(label, { exact: true }) })
const editor = (page, name) => page.getByRole('region', { name, exact: true })

function reportDates({ window: { start, end, today, timezone } }) {
  expect(timezone).toBe('Asia/Kolkata')
  expect(start).toBe(`${today.slice(0, 7)}-01`)
  expect(end).toBe(today)
  return { monthStart: start, today }
}

function monitor(page) {
  const errors = []
  const expected = []
  const seen = []
  const pending = new Set()
  const apiPath = (url) => url.split('?')[0].slice(api.length)
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() !== 'error') return
    const url = message.location().url
    const code = message.text().match(/^Failed to load resource: .*status of (\d+)/)?.[1]
    if (url.startsWith(api) && code && expected.includes(`${code} ${apiPath(url)}`)) return
    errors.push(message.text())
  })
  page.on('request', (request) => {
    if (!request.url().startsWith(api)) return
    pending.add(request)
  })
  page.on('requestfinished', (request) => pending.delete(request))
  page.on('requestfailed', (request) => {
    if (!pending.delete(request)) return
    const failure = request.failure()?.errorText || ''
    if (failure === 'net::ERR_ABORTED') return
    errors.push(`${apiPath(request.url())} ${failure}`)
  })
  page.on('response', (response) => {
    if (response.url().startsWith(api) && !response.ok()) seen.push(`${response.status()} ${apiPath(response.url())}`)
  })
  return {
    expected,
    async check() {
      await expect.poll(() => pending.size).toBe(0)
      expect(seen.toSorted()).toEqual(expected.toSorted())
      expect(errors).toEqual([])
    },
  }
}

async function navigate(page, name) {
  if (page.viewportSize().width <= 860) await button(page, 'Open menu').click()
  await link(page.getByRole('navigation', { name: 'Workspace' }), name).click()
  await expect(page.locator('h1')).toContainText(name === 'Dashboard' ? 'Welcome,' : name)
  await expect(page.locator('main .skeleton')).toHaveCount(0)
}

async function account(page, name, type, amount) {
  await button(page, 'Add account').click()
  const form = editor(page, 'New account')
  await field(form, 'Name').fill(name)
  await combo(form, 'Type').selectOption(type)
  await field(form, 'Opening balance').fill(amount)
  const created = page.waitForResponse((r) => r.url() === `${api}/accounts` && r.status() === 201)
  await button(form, 'Create account').click()
  await expect(link(page, name)).toBeVisible()
  return (await (await created).json()).id
}

async function addTransaction(page, kind, title, amount, category, account, date) {
  await button(page, 'Add transaction').click()
  const form = editor(page, 'New transaction')
  await field(form, 'Title').fill(title)
  await field(form, 'Amount').fill(amount)
  await combo(form, 'Account').selectOption({ label: `${account} (INR)` })
  await combo(form, 'Category').selectOption({ label: category })
  await field(form, 'Date').fill(date)
  const created = page.waitForResponse((r) => r.url() === `${api}/transactions` && r.status() === 201)
  await button(form, 'Save transaction').click()
  await expect(form).toHaveCount(0)
  expect(await (await created).json()).toMatchObject({ transaction_type: kind, transaction_date: date })
}

async function fits(page, width) {
  await page.evaluate(() => document.fonts.ready)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

test('analytics retains account, category, currency and period when drilling into an expense', async ({ page }) => {
  const credentials = await registerVerified(page, 'Filter Reader')
  const [dashboard] = await Promise.all([
    page.waitForResponse(`${api}/analytics/dashboard`),
    signIn(page, ...credentials),
  ])
  const { today } = reportDates(await dashboard.json())
  await navigate(page, 'Accounts')
  const bank = await account(page, 'Statement Bank', 'BANK', '1000')
  await account(page, 'Other Wallet', 'WALLET', '1000')
  await navigate(page, 'Expenses')
  await addTransaction(page, 'EXPENSE', 'Bank fare', '45.25', 'Transportation', 'Statement Bank', today)
  await addTransaction(page, 'EXPENSE', 'Cash fare', '85.70', 'Transportation', 'Other Wallet', today)
  await navigate(page, 'Analytics')
  await combo(page, 'Account').selectOption(bank)
  await combo(page, 'Interval').selectOption('weekly')
  await combo(page, 'Category').selectOption({ label: 'Transportation' })
  await combo(page, 'Period').selectOption('custom')
  await field(page, 'Start date').fill(today)
  await field(page, 'End date').fill(today)
  await expect(combo(page, 'Account')).toHaveValue(bank)
  await button(page, 'Apply filters').click()
  await expect(stat(page, 'Expenses')).toContainText('₹45.25')
  await page.reload()
  await expect(stat(page, 'Expenses')).toContainText('₹45.25')
  await expect(combo(page, 'Account')).toHaveValue(bank)
  await expect(combo(page, 'Category').locator('option:checked')).toHaveText('Transportation')
  await expect(combo(page, 'Interval')).toHaveValue('weekly')
  await expect(combo(page, 'Currency')).toHaveValue('INR')
  await expect(combo(page, 'Period')).toHaveValue('custom')
  await expect(field(page, 'Start date')).toHaveValue(today)
  await expect(field(page, 'End date')).toHaveValue(today)
  await link(table(page, 'Category changes'), 'Transportation').click()
  await expect(combo(page, 'Account filter')).toHaveValue(bank)
  await expect(combo(page, 'Currency filter')).toHaveValue('INR')
  await expect(combo(page, 'Category filter').locator('option:checked')).toHaveText('Transportation')
  await expect(link(page, 'Bank fare')).toBeVisible()
  await expect(link(page, 'Cash fare')).toHaveCount(0)
  await page.goBack()
  await page.getByRole('region', { name: 'Daily expense calendar' }).getByRole('link', { name: /45\.25/ }).click()
  await expect(field(page, 'From date')).toHaveValue(today)
  await expect(field(page, 'To date')).toHaveValue(today)
  await expect(combo(page, 'Account filter')).toHaveValue(bank)
})

test('dashboard and analytics: real data, filters, drill-down, refresh, persistence, responsive and isolation', async ({ page, context }) => {
  test.setTimeout(180000)
  const network = monitor(page)
  const credentials = await registerVerified(page, 'Asha Ledger')
  const [dashboard] = await Promise.all([
    page.waitForResponse(`${api}/analytics/dashboard`),
    signIn(page, ...credentials),
  ])
  // Use both ends of the owner's month-to-date window, even when they coincide on day one.
  const { monthStart, today } = reportDates(await dashboard.json())

  await expect(page.getByRole('heading', { name: 'Welcome, Asha Ledger' })).toBeVisible()
  await expect(stat(page, 'Total balance')).toContainText('₹0.00')
  await expect(stat(page, 'Net savings')).toContainText('₹0.00')
  await expect(page.getByText('No transactions yet.')).toBeVisible()

  await navigate(page, 'Accounts')
  const savings = await account(page, 'Savings Pot', 'SAVINGS', '10000')
  const wallet = await account(page, 'Daily Wallet', 'WALLET', '0')

  await navigate(page, 'Income')
  await addTransaction(page, 'INCOME', 'Salary credit', '25000', 'Salary', 'Savings Pot', today)

  await navigate(page, 'Categories')
  await field(page, 'Name').fill('Climbing')
  await button(page, 'Create category').click()
  await expect(row(page, 'Climbing')).toBeVisible()

  await navigate(page, 'Expenses')
  await addTransaction(page, 'EXPENSE', 'Rent', '6000', 'Rent', 'Savings Pot', today)
  await addTransaction(page, 'EXPENSE', 'Groceries', '1500', 'Food and Dining', 'Savings Pot', monthStart)
  await addTransaction(page, 'EXPENSE', 'Climbing pass', '500', 'Climbing', 'Savings Pot', today)

  await navigate(page, 'Transfers')
  await combo(page, 'From account').selectOption(savings)
  await combo(page, 'To account').selectOption(wallet)
  await field(page, 'Amount').fill('5000')
  await field(page, 'Date').fill(today)
  const transfer = page.waitForResponse((r) => r.url() === `${api}/transfers` && r.status() === 201)
  await button(page, 'Transfer money').click()
  await transfer

  await navigate(page, 'Dashboard')
  await expect(stat(page, 'Total balance')).toContainText('₹27,000.00')
  await expect(stat(page, 'Monthly income')).toContainText('₹25,000.00')
  await expect(stat(page, 'Monthly expenses')).toContainText('₹8,000.00')
  await expect(stat(page, 'Net savings')).toContainText('₹17,000.00')
  await expect(stat(page, 'Net savings')).toContainText('68.00%')
  await expect(page.getByText('Rent accounts for 75.00% of spending.')).toBeVisible()
  await expect(table(page, 'Account balances')).toContainText('Savings Pot')
  await expect(table(page, 'Account balances')).toContainText('₹22,000.00')
  await expect(table(page, 'Recent transactions')).toContainText('Climbing pass')

  await link(page, 'Open analytics').click()
  await expect(page).toHaveURL(/\/analytics/)
  await expect(page.getByRole('heading', { name: 'Analytics' })).toBeVisible()
  await expect(stat(page, 'Total balance')).toContainText('₹27,000.00')
  await expect(stat(page, 'Income')).toContainText('₹25,000.00')
  await expect(stat(page, 'Expenses')).toContainText('₹8,000.00')
  await expect(stat(page, 'Net savings')).toContainText('₹17,000.00')
  await expect(stat(page, 'Savings rate')).toContainText('68.00%')
  await expect(page.getByRole('heading', { name: 'Income vs expenses' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Expense categories' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Spending trend' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Savings growth' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Net worth trend' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Account distribution' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Daily expenses' })).toBeVisible()
  await expect(table(page, 'Top expenses')).toContainText('Rent')
  await expect(table(page, 'Account activity')).toContainText('Savings Pot')

  // category drill-down
  await page.locator('.ring-key a', { hasText: 'Rent' }).first().click()
  await expect(page).toHaveURL(/\/expenses\?/)
  await expect(page).toHaveURL(/category_id=/)
  await navigate(page, 'Analytics')

  // filter by category and custom date range
  await combo(page, 'Period').selectOption('custom')
  await field(page, 'Start date').fill(today)
  await field(page, 'End date').fill(today)
  await combo(page, 'Category').selectOption({ label: 'Rent' })
  await button(page, 'Apply filters').click()
  await expect(page).toHaveURL(/start_date=/)
  await expect(stat(page, 'Expenses')).toContainText('₹6,000.00')
  await expect(stat(page, 'Income')).toContainText('₹0.00')
  await expect(table(page, 'Top expenses')).toContainText('Rent')
  await expect(table(page, 'Top expenses')).not.toContainText('Groceries')

  // reset and account filter
  await button(page, 'Reset filters').click()
  await expect(page).toHaveURL(/\/analytics$/)
  await combo(page, 'Account').selectOption({ label: 'Daily Wallet' })
  await button(page, 'Apply filters').click()
  await expect(stat(page, 'Transactions')).toContainText('0')

  // edit and void flow
  await navigate(page, 'Transactions')
  await link(page, 'Rent').click()
  await button(page, 'Edit').click()
  await field(page, 'Amount').fill('5500')
  await button(page, 'Save changes').click()
  await expect(stat(page, 'Amount')).toContainText('₹5,500.00')

  await navigate(page, 'Analytics')
  await expect(stat(page, 'Expenses')).toContainText('₹7,500.00')
  await expect(stat(page, 'Net savings')).toContainText('₹17,500.00')

  await navigate(page, 'Transactions')
  await link(page, 'Climbing pass').click()
  page.once('dialog', (d) => d.accept())
  await button(page, 'Void').click()
  await expect(stat(page, 'Status')).toContainText('Voided')
  await navigate(page, 'Analytics')
  await expect(stat(page, 'Expenses')).toContainText('₹7,000.00')
  await expect(stat(page, 'Net savings')).toContainText('₹18,000.00')

  // URL-backed persistence
  await combo(page, 'Period').selectOption('this_month')
  await button(page, 'Apply filters').click()
  await expect(page).toHaveURL(/period=this_month/)
  await page.reload()
  await expect(combo(page, 'Period')).toHaveValue('this_month')
  await expect(stat(page, 'Expenses')).toContainText('₹7,000.00')

  // theme
  await button(page, 'Light mode').click()
  await expect(page.locator('.workspace')).toHaveClass(/theme-light/)
  await page.reload()
  await expect(page.locator('.workspace')).toHaveClass(/theme-light/)

  // responsive + accessibility
  for (const width of [360, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await fits(page, width)
    if (width === 390 || width === 1440) {
      const result = await new AxeBuilder({ page }).analyze()
      const violations = result.violations.filter((v) =>
        !(v.id === 'color-contrast' && v.nodes.every((n) => JSON.stringify(n.target).includes('go'))))
      expect(violations.map((v) => v.id)).toEqual([])
    }
  }

  await network.check()

  // user isolation
  await button(page, 'Sign out').click()
  await expect(page).toHaveURL('/login')
  const other = await context.newPage()
  const otherMonitor = monitor(other)
  await signIn(other, ...await registerVerified(other, 'Bina Other'))
  await expect(stat(other, 'Total balance')).toContainText('₹0.00')
  await navigate(other, 'Analytics')
  await expect(stat(other, 'Total balance')).toContainText('₹0.00')
  await expect(other.locator('main')).not.toContainText(/Asha|Savings Pot|Daily Wallet|Salary credit|Climbing pass/)
  await otherMonitor.check()
  await other.close()
})
