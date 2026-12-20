import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import AppRoutes from '../routes/AppRoutes'
import { authService } from '../services/authService'
import { captureEmailLink, forgetLink } from '../services/emailLink'
import { clearSession, queryClient, useAuthStore } from '../store/authStore'

function open(path) {
  render(<MemoryRouter initialEntries={[path]}>
    <QueryClientProvider client={queryClient}><AppRoutes /></QueryClientProvider>
  </MemoryRouter>)
  return userEvent.setup()
}

beforeEach(() => {
  clearSession()
  forgetLink()
  useAuthStore.setState({ google: false })
})

test('login uses password manager fields and keyboard toggles with Google disabled', async () => {
  const user = open('/login')
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeVisible()
  const password = screen.getByLabelText('Password')
  expect(password).toHaveAttribute('autocomplete', 'current-password')
  expect(screen.getByRole('button', { name: /Google sign-in unavailable/ })).toBeDisabled()
  password.focus()
  await user.tab()
  expect(screen.getByRole('button', { name: 'Show password' })).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(password).toHaveAttribute('type', 'text')
  await user.keyboard(' ')
  expect(password).toHaveAttribute('type', 'password')
})

test('registration validates matching passphrases, strength and name before sending', async () => {
  const submit = vi.spyOn(authService, 'register')
  const user = open('/register')
  const field = await screen.findByLabelText('Password')
  await user.type(field, 'short')
  expect(screen.getByText(/Too short/)).toBeVisible()
  await user.type(field, ' and much longer now!')
  expect(screen.getByText('Strong length')).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Create account' }))
  expect(await screen.findByText('Passwords don’t match.')).toBeVisible()
  expect(screen.getByText('Enter your full name.')).toBeVisible()
  expect(submit).not.toHaveBeenCalled()
})

test('password recovery always gives an eligibility-neutral message', async () => {
  const request = vi.spyOn(authService, 'forgot').mockResolvedValue({})
  const user = open('/forgot-password')
  await user.type(await screen.findByLabelText('Email address'), 'person@example.com')
  await user.click(screen.getByRole('button', { name: 'Send reset link' }))
  expect(await screen.findByText(/If eligible/)).toBeVisible()
  expect(request).toHaveBeenCalledWith({ email: 'person@example.com' })
})

test('a verification link is scrubbed before rendering and requires an explicit click', async () => {
  const verify = vi.spyOn(authService, 'verify').mockResolvedValue({})
  window.history.replaceState({}, '', '/verify-email#token=test-link')
  captureEmailLink()
  const user = open('/verify-email')
  const button = await screen.findByRole('button', { name: 'Verify email' })
  expect(verify).not.toHaveBeenCalled()
  expect(window.location.hash).toBe('')
  await user.click(button)
  expect(verify).toHaveBeenCalledWith('test-link')
  expect(await screen.findByText('Welcome back')).toBeVisible()
})

test('protected route redirects to login and failed requests permit retry', async () => {
  vi.spyOn(authService, 'login').mockRejectedValue(new Error('network'))
  const user = open('/dashboard')
  await user.type(await screen.findByLabelText('Email address'), 'person@example.com')
  await user.type(screen.getByLabelText('Password'), 'example')
  const submit = screen.getByRole('button', { name: 'Sign In' })
  await user.click(submit)
  expect(await screen.findByRole('alert')).toHaveTextContent('Please try again')
  expect(submit).toBeEnabled()
})
