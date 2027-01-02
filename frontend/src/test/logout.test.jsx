import { QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import toast from 'react-hot-toast'
import WorkspaceLayout from '../components/layout/WorkspaceLayout'
import ProtectedRoute from '../routes/ProtectedRoute'
import { api } from '../services/api'
import { finance } from '../services/financeService'
import { acceptSession, clearSession, queryClient, useAuthStore } from '../store/authStore'

function open(path = '/dashboard') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <QueryClientProvider client={queryClient}>
        <Routes>
          <Route element={<ProtectedRoute />}>
            <Route element={<WorkspaceLayout />}>
              <Route path="/dashboard" element={<p>Private dashboard</p>} />
              <Route path="/budgets" element={<p>Private budgets</p>} />
            </Route>
          </Route>
          <Route path="/login" element={<h1>Welcome back</h1>} />
        </Routes>
      </QueryClientProvider>
    </MemoryRouter>,
  )
  return userEvent.setup()
}

function mockReads() {
  return vi.spyOn(api, 'get').mockImplementation(async (path) => {
    const key = path.split('?')[0]
    if (key === '/finance/settings') return { data: { theme: 'DARK' } }
    if (key === '/notifications') return { data: { unread_count: 0, items: [] } }
    return { data: {} }
  })
}

const headerButton = (name) => within(screen.getByRole('banner')).getByRole('button', { name })

beforeEach(() => {
  clearSession()
  queryClient.clear()
  acceptSession({ user: { id: 'owner', email: 'owner@example.com', full_name: 'Fin Track' }, access_token: 'token' })
  vi.spyOn(toast, 'success').mockImplementation(() => {})
  vi.spyOn(toast, 'error').mockImplementation(() => {})
})

test('the header places a red outlined Sign Out button after the bell and supports Enter', async () => {
  mockReads()
  const post = vi.spyOn(api, 'post').mockResolvedValue({ status: 204 })
  const user = open()
  expect(await screen.findByText('Private dashboard')).toBeVisible()
  const header = screen.getByRole('banner')
  const actions = header.querySelector('.workspace-header-actions')
  const controls = actions.querySelectorAll('button')
  expect(controls).toHaveLength(2)
  expect(controls[0].classList.contains('bell')).toBe(true)
  expect(controls[1].classList.contains('btn-signout')).toBe(true)
  const signout = headerButton(/^sign out$/i)
  expect(signout).toHaveAttribute('type', 'button')
  signout.focus()
  expect(signout).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeVisible()
  expect(post).toHaveBeenCalledTimes(1)
  expect(post).toHaveBeenCalledWith('/auth/logout')
})

test('logout posts once, shows a loading state, clears cached user data and blocks protected routes', async () => {
  mockReads()
  let finish
  const post = vi.spyOn(api, 'post').mockImplementation(() => new Promise((resolve) => { finish = resolve }))
  const user = open()
  expect(await screen.findByText('Private dashboard')).toBeVisible()
  expect(queryClient.getQueryCache().getAll().length).toBeGreaterThan(0)
  const signout = headerButton(/^sign out$/i)
  await user.click(signout)
  fireEvent.click(signout)
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
  const busy = headerButton(/^signing out/i)
  expect(busy).toBeDisabled()
  expect(busy).toHaveAttribute('aria-busy', 'true')
  expect(busy).toHaveTextContent('Signing out…')
  finish({ status: 204 })
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeVisible()
  expect(useAuthStore.getState().user).toBeNull()
  expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
  cleanup()
  open('/budgets')
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeVisible()
})

test('a failed logout keeps the session and allows retry', async () => {
  mockReads()
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce({ status: 204 })
  const user = open()
  expect(await screen.findByText('Private dashboard')).toBeVisible()
  await user.click(headerButton(/^sign out$/i))
  expect(headerButton(/^sign out$/i)).toBeEnabled()
  expect(useAuthStore.getState().user).not.toBeNull()
  expect(toast.error).toHaveBeenCalledWith('Sign out failed. Check your connection and try again.')
  await user.click(headerButton(/^sign out$/i))
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeVisible()
  expect(post).toHaveBeenCalledTimes(2)
})
test('theme toggle applies immediately and persists preference without blocking on settings fetch', async () => {
  localStorage.removeItem('ft.theme')
  const get = mockReads()
  const patch = vi.spyOn(finance, 'updateSettings').mockResolvedValue({ theme: 'LIGHT' })
  const user = open()
  expect(await screen.findByText('Private dashboard')).toBeVisible()
  // initial theme from settings is DARK => button offers Light mode
  const toggle = screen.getAllByRole('button', { name: /light mode/i })[0]
  await user.click(toggle)
  // immediate visual feedback: now offers Dark mode (no API wait)
  expect(screen.getAllByRole('button', { name: /dark mode/i }).length).toBeGreaterThan(0)
  await waitFor(() => expect(patch).toHaveBeenCalled())
  expect(patch).toHaveBeenCalledWith({ theme: 'LIGHT' })
  expect(localStorage.getItem('ft.theme')).toBe('LIGHT')
  get.mockRestore()
})
