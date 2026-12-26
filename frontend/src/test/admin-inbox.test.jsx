import { expect, it, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { api } from '../services/api'
import Admin from '../pages/admin/Admin'
import { noticePath } from '../utils/notices'

function openAdmin() {
  vi.spyOn(api, 'get').mockResolvedValue({ data: {
    users: { total: 8, active: 7, inactive: 1, admins: 1, verified: 6 },
    notifications: { total: 12 }, registration_enabled: true,
    system: { database: 'healthy', email_configured: true, ai_provider_configured: false },
    ai: { requests: 72, prompt_tokens: 123, response_tokens: 55 },
    registrations: [{ day: '2026-01-01', count: 3 }], announcements: [], audit: [],
  } })
  const send = vi.spyOn(api, 'request').mockResolvedValue({ data: { replayed: false } })
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><Admin /></QueryClientProvider></MemoryRouter>)
  return send
}

it('shows aggregate activity and distinguishes service configuration', async () => {
  openAdmin()
  expect(await screen.findByRole('table')).toHaveTextContent('2026-01-01')
  expect(screen.getByText('72')).toBeVisible()
  expect(screen.getByText('Not configured')).toBeVisible()
  expect(screen.getByText('No activity recorded')).toBeVisible()
})

it('requires confirmation to pause registration', async () => {
  const send = openAdmin()
  vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true)
  const button = await screen.findByRole('button', { name: 'Pause registrations' })
  fireEvent.click(button)
  expect(send).not.toHaveBeenCalled()
  fireEvent.click(button)
  await waitFor(() => expect(send).toHaveBeenCalledWith(expect.objectContaining({
    url: '/admin/registration', method: 'put', data: { enabled: false },
  })))
})

it('trims announcement text and posts a unique publication key', async () => {
  const send = openAdmin()
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  fireEvent.change(await screen.findByLabelText('Announcement title'), { target: { value: ' Update ' } })
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Welcome' } })
  fireEvent.click(screen.getByRole('button', { name: 'Publish announcement' }))
  await waitFor(() => expect(send).toHaveBeenCalledWith(expect.objectContaining({
    url: expect.stringMatching(/^\/admin\/announcements\/[a-f0-9-]{36}$/),
    data: { title: 'Update', message: 'Welcome' },
  })))
})

it('uses local alert destinations only', () => {
  const item = { entity_type: 'insight', action_url: '//external.invalid' }
  expect(noticePath({ ...item, notification_type: 'UNUSUAL_SPENDING' })).toBe('/anomalies')
  expect(noticePath({ ...item, notification_type: 'SYSTEM' })).toBe('/savings-insights')
  expect(noticePath({ entity_type: 'security' })).toBe('/account')
})
