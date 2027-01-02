import { readFileSync } from 'node:fs'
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
const entries = (page) => page.locator('table[aria-label^="Transaction history"] tbody tr')

// A rejected file and deliberately foreign lookups are asserted explicitly. Any other
// non-2xx API response, transport failure or browser error fails the scenario.
function monitor(page) {
  const errors = []
  const expected = []
  const seen = []
  const pending = new Set()
  const requests = []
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
    requests.push(`${request.method()} ${apiPath(request.url())}`)
  })
  page.on('requestfinished', (request) => pending.delete(request))
  page.on('requestfailed', (request) => {
    if (!pending.delete(request)) return
    const failure = request.failure()?.errorText || 'unknown'
    // Ignore browser-side cancellations (navigation/query abort), not transport/server failures.
    if (failure === 'net::ERR_ABORTED') return
    errors.push(`${apiPath(request.url())} ${failure}`)
  })
  page.on('response', (response) => {
    if (response.url().startsWith(api) && !response.ok()) seen.push(`${response.status()} ${apiPath(response.url())}`)
  })
  return {
    expected, requests,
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
  await expect(page.locator('h1')).toHaveText(name === 'Dashboard' ? /^Welcome,/ : name)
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

async function add(page, title, amount, category, double = false) {
  await button(page, 'Add transaction').click()
  const form = editor(page, 'New transaction')
  await field(form, 'Title').fill(title)
  await field(form, 'Amount').fill(amount)
  await combo(form, 'Account').selectOption({ label: 'Rainy Day (INR)' })
  await combo(form, 'Category').selectOption({ label: category })
  const created = page.waitForResponse((r) => r.url() === `${api}/transactions` && r.status() === 201)
  const save = button(form, 'Save transaction')
  if (double) await save.dblclick()
  else await save.click()
  await expect(form).toHaveCount(0)
  await expect(link(page, title)).toHaveCount(1)
  return (await created).json()
}

async function initialTotals(page, month) {
  const balances = table(page, 'Account balances')
  await expect(row(balances, 'Rainy Day')).toContainText('₹22,000.00')
  await expect(row(balances, 'Trail Wallet')).toContainText('₹5,000.00')
  await expect(stat(page, 'Total balance')).toContainText('₹27,000.00')
  await expect(stat(page, 'Monthly income')).toContainText('₹25,000.00')
  await expect(stat(page, 'Monthly expenses')).toContainText('₹8,000.00')
  await expect(stat(page, 'Net savings')).toContainText('₹17,000.00')
  await expect(stat(page, 'Net savings')).toContainText('68.00%')
  await expect(row(table(page, 'Monthly summary'), month).locator('td')).toHaveText([
    month, '₹25,000.00', '₹8,000.00', '₹17,000.00',
  ])
}

async function validImage(page) {
  const data = await page.evaluate(() => {
    const canvas = document.createElement('canvas')
    canvas.width = 240
    canvas.height = 60
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = 'white'
    ctx.fillRect(0, 0, 240, 60)
    ctx.fillStyle = 'black'
    ctx.fillText('Paid · test receipt', 20, 30)
    return canvas.toDataURL().split(',')[1]
  })
  return { name: 'payment.png', mimeType: 'image/png', buffer: Buffer.from(data, 'base64') }
}

async function receiptFlow(page, id, network) {
  const upload = page.getByLabel('Choose file')
  const image = await validImage(page)
  network.expected.push(`400 /transactions/${id}/receipts`)
  await upload.setInputFiles({ ...image, buffer: Buffer.from('not an image') })
  await expect(page.getByText(/Receipt content is invalid/)).toBeVisible()
  await expect(page.getByText('No receipts found.')).toBeVisible()
  await upload.setInputFiles(image)
  await expect(row(table(page, 'Receipts'), image.name)).toBeVisible()
  await button(page, 'Preview').click()
  const dialog = page.getByRole('dialog', { name: 'Receipt preview' })
  await expect(dialog.getByRole('img')).toHaveJSProperty('naturalWidth', 240)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(button(page, 'Preview')).toBeFocused()
  const pending = page.waitForEvent('download')
  await button(page, 'Download').click()
  const file = await pending
  expect(file.suggestedFilename()).toBe(image.name)
  expect(readFileSync(await file.path()).equals(image.buffer)).toBe(true)
  await file.delete()
  page.once('dialog', (prompt) => prompt.accept())
  await button(page, 'Remove').click()
  await expect(page.getByText('No receipts found.')).toBeVisible()
  // Leave a real, readable second object for the foreign-user check.
  const second = page.waitForResponse((r) => r.url().endsWith(`/${id}/receipts`) && r.status() === 201)
  await upload.setInputFiles({ ...image, name: 'private.png' })
  await expect(page.getByText('private.png')).toBeVisible()
  return (await (await second).json()).id
}

test('dashboard shortcuts, currency filters, debt and card repayment reconcile after reload', async ({ page }) => {
  test.setTimeout(90000)
  await signIn(page, ...await registerVerified(page, 'Currency Reader'))
  await link(page, 'Create your first account').click()
  const form = editor(page, 'New account')
  await field(form, 'Name').fill('Card')
  await combo(form, 'Type').selectOption('CREDIT_CARD')
  await field(form, 'Opening balance').fill('-100.25')
  await field(form, 'Credit limit (optional)').fill('1000')
  await combo(form, 'Icon').selectOption('CreditCard')
  await button(form, 'Create account').click()
  await link(page, 'Card').click()
  await expect(stat(page, 'Available')).toContainText('₹899.75')
  await link(page, 'Close').click()
  const bank = await account(page, 'Local bank', 'BANK', '500')
  await navigate(page, 'Dashboard')
  await link(page, 'Add account').click()
  const walletForm = editor(page, 'New account')
  await field(walletForm, 'Name').fill('Travel wallet')
  await combo(walletForm, 'Type').selectOption('WALLET')
  await field(walletForm, 'Currency').fill('USD')
  await field(walletForm, 'Opening balance').fill('80.25')
  const createdWallet = page.waitForResponse((r) => r.url() === `${api}/accounts` && r.request().method() === 'POST' && r.status() === 201)
  await button(walletForm, 'Create account').click()
  await createdWallet
  await expect(link(page, 'Travel wallet')).toBeVisible()
  if (await walletForm.isVisible()) await button(walletForm, 'Cancel').click()
  await expect(walletForm).toHaveCount(0)
  const tx = editor(page, 'New transaction')
  for (const [action, title, amount, category, account] of [
    ['Add expense', 'Travel fare', '30.01', 'Transportation', 'Travel wallet (USD)'],
    ['Add income', 'Local salary', '20.25', 'Salary', 'Local bank (INR)'],
  ]) {
    await navigate(page, 'Dashboard')
    await link(page, action).click()
    await expect(combo(tx, 'Type')).toBeDisabled()
    await field(tx, 'Title').fill(title)
    await field(tx, 'Amount').fill(amount)
    await combo(tx, 'Category').selectOption({ label: category })
    await combo(tx, 'Account').selectOption({ label: account })
    await button(tx, 'Save transaction').click()
    await expect(link(page, title)).toBeVisible()
  }
  await navigate(page, 'Dashboard')
  await expect(stat(page, 'Total balance')).toContainText('₹420.00')
  await expect(stat(page, 'Monthly expenses')).toContainText('₹0.00')
  await combo(page, 'Currency').selectOption('USD')
  await expect(stat(page, 'Total balance')).toContainText('USD 50.24')
  await page.reload()
  await expect(combo(page, 'Currency')).toHaveValue('USD')
  await expect(stat(page, 'Monthly expenses')).toContainText('USD 30.01')
  await expect(table(page, 'Account balances')).not.toContainText('Local bank')
  await link(page, 'Travel wallet').click()
  await link(page, 'Account history').click()
  await expect(entries(page)).toHaveCount(1)
  await expect(entries(page)).toContainText('Travel fare')
  await navigate(page, 'Analytics')
  await combo(page, 'Account').selectOption({ label: 'Travel wallet' })
  await expect(combo(page, 'Currency')).toHaveValue('USD')
  await button(page, 'Apply filters').click()
  await expect(stat(page, 'Expenses')).toContainText('USD 30.01')
  await combo(page, 'Currency').selectOption('INR')
  await expect(combo(page, 'Account')).toHaveValue('')
  await button(page, 'Apply filters').click()
  await expect(stat(page, 'Total liabilities')).toContainText('₹100.25')
  await navigate(page, 'Dashboard')
  await link(page, 'Transfer money').click()
  await combo(page, 'From account').selectOption(bank)
  await expect(combo(page, 'To account').locator('option')).toHaveText(['Select destination', 'Card (INR)'])
  await navigate(page, 'Bills')
  await button(page, 'Add bill').click()
  const bill = editor(page, 'New bill')
  await field(bill, 'Title').fill('Card payment')
  await field(bill, 'Amount').fill('75.25')
  await combo(bill, 'Account').selectOption(bank)
  await combo(bill, 'Bill type').selectOption('CREDIT_CARD')
  await combo(bill, 'Destination account').selectOption({ label: 'Card (INR)' })
  await button(bill, 'Save bill').click()
  page.once('dialog', d => d.accept())
  await button(page, 'Pay bill').click()
  await link(page, 'View payment').click()
  await expect(table(page, 'Transfers')).toContainText('Bill payment')
  await expect(button(page, 'Reverse')).toHaveCount(0)
  await link(page, 'All transfers').click()
  await expect(table(page, 'Transfers').locator('tbody tr')).toHaveCount(1)
  await navigate(page, 'Analytics')
  await page.reload()
  for (const [metric, amount] of [['Total assets', '445.00'], ['Total liabilities', '25.00'],
    ['Net worth', '420.00'], ['Expenses', '0.00'], ['Income', '20.25']]) {
    await expect(stat(page, metric)).toContainText(`₹${amount}`)
  }
})

test('two verified users: ledger, receipts, transfers, history, persistence and isolation', async ({ page, context }) => {
  test.setTimeout(120000)
  const network = monitor(page)
  await signIn(page, ...await registerVerified(page, 'Anita Reader'))
  await expect(page.getByRole('heading', { name: 'Welcome to your workspace' })).toBeVisible()
  await expect(stat(page, 'Total balance')).toContainText('₹0.00')
  await expect(stat(page, 'Net savings')).toContainText('0.00%')

  await navigate(page, 'Accounts')
  const bank = await account(page, 'Rainy Day', 'SAVINGS', '10000')
  const wallet = await account(page, 'Trail Wallet', 'WALLET', '0')
  await link(page, 'Rainy Day').click()
  await expect(stat(page, 'Current balance')).toContainText('₹10,000.00')
  await button(page, 'Edit account').click()
  await field(page, 'Description').fill('Private reserve')
  await button(page, 'Save changes').click()
  await expect(page.getByText('Private reserve')).toBeVisible()

  await navigate(page, 'Income')
  const salary = await add(page, 'Monthly pay', '25000', 'Salary', true)
  expect(network.requests.filter((r) => r === 'POST /transactions')).toHaveLength(1)
  await navigate(page, 'Categories')
  await expect(table(page, 'All categories').locator('tbody tr')).toHaveCount(30)
  await field(page, 'Name').fill('Sports')
  await button(page, 'Create category').click()
  await button(row(page, 'Sports'), 'Edit').click()
  await field(page, 'Name').fill('Climbing')
  await button(page, 'Save changes').click()
  await expect(row(page, 'Climbing')).toContainText('Custom')
  await combo(page, 'Filter category type').selectOption('INCOME')
  await expect(row(page, 'Climbing')).toHaveCount(0)
  await expect(row(page, 'Salary')).toContainText('Protected')
  await combo(page, 'Filter category type').selectOption('EXPENSE')
  await button(row(page, 'Climbing'), 'Edit').click()
  await field(page, 'Name').fill('Discarded')
  await button(page, 'Cancel').click()
  await expect(field(page, 'Name')).toHaveValue('')
  await expect(row(page, 'Climbing')).toContainText('Custom')

  await navigate(page, 'Expenses')
  const rent = await add(page, 'Studio rent', '6000', 'Rent')
  const custom = await add(page, 'Gym pass', '500', 'Climbing')
  for (const title of ['Breakfast', 'Lunch', 'Dinner']) await add(page, title, '500', 'Food and Dining')
  await expect(page.getByText(/Matching income:/)).toContainText('Expenses: ₹8,000.00')

  await navigate(page, 'Transfers')
  await combo(page, 'From account').selectOption(bank)
  await combo(page, 'To account').selectOption(wallet)
  await field(page, 'Amount').fill('5000')
  await field(page, 'Reference').fill('Move to Trail Wallet')
  const posted = page.waitForResponse((r) => r.url() === `${api}/transfers` && r.status() === 201)
  await button(page, 'Transfer money').dblclick()
  const transfer = await (await posted).json()
  await expect(table(page, 'Transfers').locator('tbody tr')).toHaveCount(1)
  expect(network.requests.filter((r) => r === 'POST /transfers')).toHaveLength(1)
  await navigate(page, 'Dashboard')
  await initialTotals(page, salary.transaction_date.slice(0, 7))
  await expect(row(table(page, 'Spending'), 'Climbing')).toContainText('₹500.00')
  await combo(page, 'Group spending by').selectOption('account')
  await expect(row(table(page, 'Spending'), 'Rainy Day')).toContainText('₹8,000.00')
  await network.check()
  await page.reload()
  await initialTotals(page, salary.transaction_date.slice(0, 7))

  await navigate(page, 'Transactions')
  const apply = () => button(page, 'Apply filters').click()
  await field(page, 'Search transactions').fill('gym')
  await combo(page, 'Type filter').selectOption('EXPENSE')
  await combo(page, 'Category filter').selectOption(custom.category_id)
  await combo(page, 'Account filter').selectOption(bank)
  await field(page, 'From date').fill(custom.transaction_date)
  await field(page, 'To date').fill(custom.transaction_date)
  await field(page, 'Minimum amount').fill('499.99')
  await field(page, 'Maximum amount').fill('500')
  await apply()
  await expect(entries(page)).toHaveCount(1)
  await expect(entries(page)).toContainText('Gym pass')
  await field(page, 'Search transactions').fill('absent')
  await apply()
  await expect(page.getByText(/No transactions found/)).toBeVisible()
  await button(page, 'Clear').click()
  await expect(entries(page)).toHaveCount(7)
  await combo(page, 'Rows per page').selectOption('5')
  await combo(page, 'Sort by').selectOption('amount')
  await combo(page, 'Sort order').selectOption('asc')
  await apply()
  await expect(entries(page)).toHaveCount(5)
  await expect(entries(page).first()).toContainText('₹500.00')
  await expect(entries(page).last()).toContainText('TRANSFER')
  await expect(page.getByText(/Matching income:/)).toContainText('₹25,000.00 · Expenses: ₹8,000.00')
  await button(page, 'Next').click()
  await expect(entries(page)).toHaveCount(2)
  await expect(entries(page).first()).toContainText('Studio rent')
  await expect(entries(page).last()).toContainText('Monthly pay')
  await button(page, 'Previous').click()
  await expect(entries(page)).toHaveCount(5)
  await combo(page, 'Sort order').selectOption('desc')
  await apply()
  await expect(entries(page).first()).toContainText('Monthly pay')
  await link(page, 'Studio rent').click()
  await expect(page).toHaveURL(`/transactions/${rent.id}`)
  const receipt = await receiptFlow(page, rent.id, network)
  await network.check()
  await page.reload()
  await expect(page.getByText('private.png')).toBeVisible()
  await button(page, 'Edit').click()
  await field(page, 'Amount').fill('5500')
  await button(page, 'Save changes').click()
  await expect(stat(page, 'Amount')).toContainText('₹5,500.00')
  await navigate(page, 'Dashboard')
  await expect(stat(page, 'Total balance')).toContainText('₹27,500.00')
  await expect(row(table(page, 'Account balances'), 'Rainy Day')).toContainText('₹22,500.00')
  await expect(stat(page, 'Monthly expenses')).toContainText('₹7,500.00')

  for (const [section, name] of [['Accounts', 'Trail Wallet'], ['Categories', 'Climbing']]) {
    await navigate(page, section)
    const item = row(page, name)
    page.once('dialog', (prompt) => prompt.accept())
    await button(item, 'Archive').click()
    await expect(item).toContainText('Archived')
    await button(item, 'Restore').click()
    await expect(item).toContainText('Active')
  }
  await navigate(page, 'Expenses')
  await link(page, 'Gym pass').click()
  page.once('dialog', (prompt) => prompt.dismiss())
  await button(page, 'Void').click()
  await expect(stat(page, 'Status')).toContainText('Active')
  page.once('dialog', (prompt) => prompt.accept())
  await button(page, 'Void').click()
  await expect(stat(page, 'Status')).toContainText('Voided')
  await expect(button(page, 'Edit')).toHaveCount(0)
  await navigate(page, 'Transactions')
  await expect(entries(page)).toHaveCount(6)
  await expect(link(page, 'Gym pass')).toHaveCount(0)
  await field(page, 'Include voided').check()
  await apply()
  await expect(row(page, 'Gym pass')).toContainText('Voided')
  await expect(page.getByText(/Matching income:/)).toContainText('Expenses: ₹7,000.00')
  await link(page, 'Rainy Day → Trail Wallet').click()
  await expect(page).toHaveURL(`/transfers/${transfer.id}`)
  page.once('dialog', (prompt) => prompt.accept())
  await button(page, 'Reverse').click()
  await expect(page.getByText('Reversed', { exact: true })).toBeVisible()
  await navigate(page, 'Dashboard')
  await expect(stat(page, 'Total balance')).toContainText('₹28,000.00')
  await expect(row(table(page, 'Account balances'), 'Rainy Day')).toContainText('₹28,000.00')
  await expect(stat(page, 'Monthly expenses')).toContainText('₹7,000.00')
  await network.check()

  // Keep this document alive across the account switch, including the query client.
  await button(page, 'Sign out').click()
  await expect(page).toHaveURL('/login')
  const another = await context.newPage()
  const secondMonitor = monitor(another)
  for (const path of ['/dashboard', '/accounts', `/transactions/${rent.id}`, '/transfers', '/categories', '/expenses', '/income']) {
    await another.goto(path)
    await expect(another).toHaveURL('/login')
  }
  const reader = await registerVerified(another, 'Bina Reader')
  await secondMonitor.check()
  await another.close()
  await page.evaluate(() => {
    window.foreignRendered = false
    new MutationObserver(() => {
      if (/Rainy Day|Trail Wallet|Climbing|Studio rent|private\.png|Monthly pay/.test(document.body.innerText)) window.foreignRendered = true
    }).observe(document.body, { childList: true, subtree: true, characterData: true })
  })
  const login = page.waitForResponse((r) => r.url() === `${api}/auth/login`)
  await signIn(page, ...reader)
  await expect(page.getByRole('heading', { name: 'Welcome to your workspace' })).toBeVisible()
  await expect(stat(page, 'Total balance')).toContainText('₹0.00')
  await navigate(page, 'Accounts')
  await expect(page.getByText(/No accounts yet/)).toBeVisible()
  await navigate(page, 'Categories')
  await expect(table(page, 'All categories').locator('tbody tr')).toHaveCount(30)
  await navigate(page, 'Transactions')
  await expect(page.getByText(/No transactions found/)).toBeVisible()
  await navigate(page, 'Transfers')
  await expect(page.getByText('No transfers yet.')).toBeVisible()
  expect(await page.evaluate(() => window.foreignRendered)).toBe(false)
  const storage = await page.evaluate(() => ({
    session: sessionStorage.length,
    local: Object.keys(localStorage).sort(),
  }))
  expect(storage.session).toBe(0)
  // Theme/sidebar preferences may be persisted; auth/session state must not be.
  expect(storage.local.filter((k) => !['ft.sidebar', 'ft.theme'].includes(k))).toEqual([])
  await network.check()
  const { access_token } = await (await login).json()
  for (const path of [`/categories/${custom.category_id}`, `/transactions/${rent.id}/receipts`, `/receipts/${receipt}/download`]) {
    const response = await page.request.get(api + path, { headers: { Authorization: `Bearer ${access_token}` } })
    expect(response.status()).toBe(404)
    expect((await response.json()).error.code).toBe('not_found')
  }
  for (const path of [`/transactions/${rent.id}`, `/accounts/${bank}`, `/transfers/${transfer.id}`]) {
    network.expected.push(`404 ${path}`)
    await page.goto(path)
    await expect(page.getByRole('alert')).toContainText('Record not found.')
    await expect(page.locator('main')).not.toContainText(/Rainy Day|Studio rent|private\.png|Trail Wallet/)
    await network.check()
  }
})

async function fits(page, width) {
  await page.evaluate(() => document.fonts.ready)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  const clipped = await page.locator('main :is(.panel,.table-wrap,.stat-card,input,select,button,textarea)').evaluateAll((elements) =>
    elements.filter((el) => {
      const style = getComputedStyle(el)
      const hidden = style.overflowX === 'hidden' || style.overflowX === 'clip' || style.overflow === 'hidden'
      const box = el.getBoundingClientRect()
      return box.left < -1 || box.right > innerWidth + 1 || (!hidden && el.scrollWidth > el.clientWidth + 1)
    }).map((el) => `${el.tagName} ${el.className} ${el.getAttribute('name') || ''}`))
  expect(clipped).toEqual([])
}

async function accessible(page) {
  const result = await new AxeBuilder({ page }).analyze()
  const violations = result.violations.filter((v) =>
    !(v.id === 'color-contrast' && v.nodes.every((n) => JSON.stringify(n.target).includes('go'))))
  expect(violations.map((v) => [v.id, v.nodes.map((n) => n.target)])).toEqual([])
}

test('workspace navigation, forms, tables, receipts and themes at five widths; session expiry', async ({ page }) => {
  test.setTimeout(150000)
  const network = monitor(page)
  await signIn(page, ...await registerVerified(page, 'Responsive Reader'))
  await navigate(page, 'Accounts')
  await account(page, 'Rainy Day', 'SAVINGS', '10000')
  await account(page, 'Pocket', 'WALLET', '0')
  await navigate(page, 'Expenses')
  await add(page, 'Commuter rail', '10.01', 'Transportation')
  await link(page, 'Commuter rail').click()
  const uploaded = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/receipts'), { timeout: 8000 })
  await page.getByLabel('Choose file').setInputFiles(await validImage(page))
  expect((await uploaded).status()).toBe(201)
  await expect(page.getByText('payment.png')).toBeVisible()
  // Activate the newly visible button before the browser delivers the
  // breakpoint change. Only the return to desktop should close the menu.
  const desktop = page.viewportSize()
  await page.locator('button[aria-label="Open menu"]').evaluate(open => {
    window.addEventListener('resize', () => open.click(), { once: true })
  })
  await page.setViewportSize({ width: 360, height: 900 })
  await expect(page.getByRole('dialog', { name: 'Workspace menu' })).toBeVisible()
  await page.setViewportSize(desktop)
  await expect(page.locator('dialog.workspace-menu')).toHaveJSProperty('open', false)
  await expect(page.getByRole('navigation', { name: 'Workspace' })).toBeVisible()
  for (const width of [360, 390, 768, 1024, 1440]) {
    await test.step(`${width}px`, async () => {
      await page.setViewportSize({ width, height: 900 })
      const open = button(page, 'Open menu')
      if (width <= 860) {
        await expect(page.getByRole('navigation')).toHaveCount(0)
        await open.focus()
        await page.keyboard.press('Enter')
        await expect(page.getByRole('dialog')).toBeVisible()
        await page.keyboard.press('Tab')
        await expect(button(page, 'Close menu')).toBeFocused()
        await page.keyboard.press('Escape')
        await expect(open).toBeFocused()
      } else {
        await expect(open).toBeHidden()
        await expect(page.getByRole('navigation')).toBeVisible()
      }
      await navigate(page, 'Dashboard')
      await expect(page.locator('main')).toBeFocused()
      await expect(page.locator('.workspace')).toHaveClass(/theme-dark/)
      await expect(stat(page, 'Total balance')).toContainText('₹9,989.99')
      await fits(page, width)
      if (width === 360 || width === 1440) await accessible(page)
      await navigate(page, 'Accounts')
      await button(page, 'Add account').click()
      await expect(field(page, 'Name')).toBeFocused()
      await page.keyboard.press('Tab')
      await expect(combo(page, 'Type')).toBeFocused()
      await combo(page, 'Type').selectOption('CREDIT_CARD')
      await field(page, 'Credit limit (optional)').fill('5000')
      await fits(page, width)
      await page.keyboard.press('Escape')
      await expect(button(page, 'Add account')).toBeFocused()
      await link(page, 'Rainy Day').click()
      await expect(stat(page, 'Current balance')).toContainText('₹9,989.99')
      await fits(page, width)
      for (const section of ['Income', 'Expenses', 'Categories', 'Transfers', 'Transactions']) {
        await navigate(page, section)
        await fits(page, width)
      }
      await button(page, 'Add transaction').click()
      await field(editor(page, 'New transaction'), 'Amount').fill('1.999')
      await expect(field(editor(page, 'New transaction'), 'Amount')).not.toHaveJSProperty('validationMessage', '')
      expect(await field(editor(page, 'New transaction'), 'Amount').evaluate((el) => el.validity.patternMismatch)).toBe(true)
      await fits(page, width)
      if (width === 390 || width === 1440) await accessible(page)
      await button(page, 'Cancel').click()
      await link(page, 'Commuter rail').click()
      await expect(page.getByText('payment.png')).toBeVisible()
      await expect(page.getByLabel('Choose file')).toBeEnabled()
      await fits(page, width)
      await button(page, 'Preview').press('Enter')
      await expect(button(page, 'Close preview')).toBeFocused()
      await page.keyboard.press('Escape')
      await expect(button(page, 'Preview')).toBeFocused()
      if (width === 360 || width === 1440) await accessible(page)
      await network.check()
    })
  }
  await button(page, 'Light mode').click()
  await expect(page.locator('.workspace')).toHaveClass(/theme-light/)
  await network.check()
  await page.reload()
  await expect(page.locator('.workspace')).toHaveClass(/theme-light/)
  await expect(page.getByText('payment.png')).toBeVisible()
  await accessible(page)
  await button(page, 'Dark mode').click()
  await expect(page.locator('.workspace')).toHaveClass(/theme-dark/)
  await network.check()
  const response = await page.request.post(`${api}/auth/logout`, {
    headers: { Origin: new URL(page.url()).origin, 'X-FinTrack-CSRF': '1' },
  })
  expect(response.status()).toBe(204)
  network.expected.push('401 /auth/me', '401 /auth/refresh')
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await expect(page).toHaveURL('/login')
  await expect(page.getByText(/Your session ended/)).toBeVisible()
  await expect(page.getByText('payment.png')).toHaveCount(0)
  await network.check()
})
