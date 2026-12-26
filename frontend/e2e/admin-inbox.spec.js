import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const confirm = async (page, name) => {
  page.once('dialog', dialog => dialog.accept())
  await button(page, name).click()
}

test('administrators can publish once and withdraw a notice', async ({ page }) => {
  await page.goto('/login')
  await signIn(page, 'admin@example.com', process.env.FINTRACK_SAMPLE_PASSWORD, 'Test Administrator')
  await page.getByRole('link', { name: 'Admin', exact: true }).click()
  await expect(page.getByRole('table', { name: 'Daily registrations' })).toBeVisible()
  await page.getByLabel('Announcement title').fill('Saturday service')
  await page.getByLabel('Message', { exact: true }).fill('The help center will reopen at noon.')
  await confirm(page, 'Publish announcement')
  await expect(button(page, 'Withdraw')).toBeVisible()
  await expect(page.getByText(/ANNOUNCEMENT · CREATE/)).toBeVisible()
  await button(page, 'Open notifications, 1 unread').click()
  await expect(page.locator('#notification-list')).toContainText('Saturday service')
  await page.keyboard.press('Escape')
  await confirm(page, 'Withdraw')
  await expect(page.getByText('Withdrawn')).toBeVisible()
  await expect(button(page, 'Open notifications, 0 unread')).toBeVisible()
  await page.reload()
  await expect(page.getByText(/ANNOUNCEMENT · ARCHIVE/)).toBeVisible()
})

test('member preferences persist and administration is inaccessible on mobile', async ({ page }) => {
  await signIn(page, ...await registerVerified(page, 'Inbox Reader'))
  await expect(page.getByRole('link', { name: 'Admin', exact: true })).toHaveCount(0)
  await page.goto('/admin')
  await expect(page).toHaveURL('/unauthorized')
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/notifications')
  await page.getByText('Reminder preferences', { exact: true }).click()
  await page.getByLabel('In-app notifications').uncheck()
  await button(page, 'Save preferences').click()
  await expect(page.getByText('Preferences saved.')).toBeVisible()
  await page.reload()
  await page.getByText('Reminder preferences', { exact: true }).click()
  await expect(page.getByLabel('In-app notifications')).toBeVisible()
  await expect(page.getByLabel('In-app notifications')).not.toBeChecked()
  await page.getByLabel('Notification type').selectOption('UNUSUAL_SPENDING')
  await expect(page.getByText(/No notifications here/)).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
})
