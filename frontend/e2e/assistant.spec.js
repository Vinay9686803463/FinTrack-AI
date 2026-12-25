import { test, expect } from '@playwright/test'
import { registerVerified, signIn } from './e2e/authHelpers.js'

const api = process.env.VITE_API_BASE_URL

test.describe('AI Assistant', () => {
  test('AI Assistant page loads and shows chat interface', async ({ page }) => {
    await registerVerified(page)
    await page.goto('/ai-assistant')
    await expect(page.locator('main h1')).toContainText('AI Assistant')
    await expect(page.locator('text=Conversations')).toBeVisible()
    await expect(page.locator('text=Chat')).toBeVisible()
  })

  test('AI Assistant consent toggle works', async ({ page }) => {
    await registerVerified(page)
    await page.goto('/ai-assistant')
    // Initially consent may not be granted
    const consentGranted = page.getByText('Consent: Granted')
    if (!(await consentGranted.isVisible())) {
      await page.getByRole('button', { text: 'Grant consent' }).click()
      await expect(consentGranted).toBeVisible({ timeout: 5000 })
    }
  })

  test('AI Assistant can send a message', async ({ page }) => {
    await registerVerified(page)
    await page.goto('/ai-assistant')
    await page.getByRole('button', { text: 'Grant consent' }).click()
    await page.getByRole('textbox', { name: 'Message' }).fill('How much did I spend?')
    await page.getByRole('button', { type: 'submit' }).click()
    // Wait for response or loading state
    await expect(page.getByText(/FinTrack AI is thinking|Assistant message/)).toBeVisible({ timeout: 8000 })
  })

  test('AI Assistant conversation rename works', async ({ page }) => {
    await registerVerified(page)
    await page.goto('/ai-assistant')
    await page.getByRole('button', { text: 'Grant consent' }).click()
    // Find a conversation to rename
    const firstConv = page.locator('button').filter({ hasText: /Budget|Renamed|New chat/ }).first()
    const beforeTitle = await firstConv.textContent()
    await firstConv.click({ button: 'double' }) // double-click to rename or use menu
    // Try the rename pattern
    await page.getByRole('button', { name: 'Rename' }).click()
    await page.getByRole('textbox', { name: 'Conversation title' }).fill('Renamed via E2E')
    await page.getByRole('button', { name: 'Save' }).click()
    await expect(firstConv).toHaveText('Renamed via E2E')
  })

  test('AI Assistant quota display appears', async ({ page }) => {
    await registerVerified(page)
    await page.goto('/ai-assistant')
    // Check usage indicator is present
    await expect(page.locator('text=Usage today')).toBeVisible()
  })
})
