import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import { expect } from '@playwright/test'

const inbox = process.env.FINTRACK_TEST_INBOX

function findLink(path, email) {
  for (const file of readdirSync(inbox)) {
    const raw = readFileSync(join(inbox, file), 'utf8').replace(/=\r?\n/g, '').replaceAll('=3D', '=')
    if (!raw.includes(email)) continue
    const match = raw.match(new RegExp(`http://127\\.0\\.0\\.1:5184/${path}#token=[a-zA-Z0-9_-]{64}`))
    if (match) return match[0]
  }
}

export async function openMail(page, path, email) {
  await expect.poll(() => Boolean(findLink(path, email))).toBe(true)
  await page.goto(findLink(path, email))
  await expect(page).toHaveURL(`/${path}`)
}

export async function passwordFields(page, password) {
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password', { exact: true }).fill(password)
}

export async function signIn(page, email, password, name = 'FinTrack Reader') {
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await expect(page.getByRole('heading', { name: `Welcome, ${name}` })).toBeVisible()
}

export async function registerVerified(page, name) {
  const email = `finance-${randomUUID().slice(0, 12)}@example.com`
  const password = randomUUID() + ' ₹'
  await page.goto('/register')
  await page.getByLabel('Full name').fill(name)
  await page.getByLabel('Email address').fill(email)
  await passwordFields(page, password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Check your email')).toBeVisible()
  await openMail(page, 'verify-email', email)
  await page.getByRole('button', { name: 'Verify email' }).click()
  await expect(page).toHaveURL('/login')
  return [email, password, name]
}
