import { expect, test } from '@playwright/test'
import { registerVerified, signIn } from './authHelpers.js'

test('AI Assistant page loads, consent and mock chat flow', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'AI Tester')
  await signIn(page, email, password, name)
  await page.goto('/ai-assistant')
  await expect(page.getByRole('heading', { name: 'AI Assistant' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Conversations' })).toBeVisible()
  await expect(page.getByText(/Usage today: 0 \/ 50 \(remaining 50\)/)).toBeVisible()

  // Consent is required first.
  await expect(page.getByText('Required before sending data to AI')).toBeVisible()
  await page.getByRole('button', { name: /Grant consent/ }).click()
  await expect(page.getByText('Consent: Granted')).toBeVisible()

  // The send control stays disabled until consent is granted.
  const send = page.getByRole('button', { name: 'Send', exact: true })
  await expect(send).toBeDisabled()

  // Create a conversation via the composer.
  const area = page.getByPlaceholder('Ask about your finances...')
  await area.fill('How much did I spend?')
  await send.click()
  await expect(page.getByText('Mock AI response.')).toBeVisible({ timeout: 15000 })
  await expect(page.getByRole('region', { name: 'Chat' }).getByText('How much did I spend?')).toBeVisible()

  // A conversation appears in the sidebar (persistence).
  const sidebar = page.getByRole('region', { name: 'Conversations' })
  await expect(sidebar.getByRole('button', { name: 'How much did I spend?' })).toBeVisible()

  // Quota advanced after the chat request.
  await expect(page.getByText(/Usage today: 1 \/ 50 \(remaining 49\)/)).toBeVisible()
})

test('AI Assistant conversation rename and delete', async ({ page }) => {
  const [email, password, name] = await registerVerified(page, 'AI Renamer')
  await signIn(page, email, password, name)
  await page.goto('/ai-assistant')
  await expect(page.getByRole('heading', { name: 'Conversations' })).toBeVisible()
  // No conversations initially.
  await expect(page.getByText('No conversations yet.')).toBeVisible()
  // New chat creates one.
  await page.getByRole('button', { name: 'New chat' }).click()
  await expect(page.getByText('New chat')).toBeVisible()
  // Rename it.
  await page.getByRole('button', { name: 'Rename' }).first().click()
  const input = page.getByLabel('Conversation title')
  await input.fill('Renamed chat')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Renamed chat' })).toBeVisible()
  // Delete it.
  await page.getByRole('button', { name: 'Delete' }).first().click()
  await expect(page.getByText('No conversations yet.')).toBeVisible()
})
