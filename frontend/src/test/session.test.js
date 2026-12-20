import { afterEach, beforeEach, expect, test } from 'vitest'
import { api } from '../services/api'
import { authService, restoreAuth } from '../services/authService'
import { acceptSession, clearSession, queryClient, useAuthStore } from '../store/authStore'

const initialAdapter = api.defaults.adapter
const user = { id: 'owner', role: 'USER' }
const privateRequest = () => api.get('/users/me', { private: true })
const denied = (config) => Promise.reject({ config, response: { status: 401 } })

beforeEach(() => {
  acceptSession({ user, access_token: 'old' })
})
afterEach(() => {
  api.defaults.adapter = initialAdapter
  clearSession()
})

test('three concurrent 401s share one refresh and retry with the replacement token', async () => {
  let refresh = 0
  let calls = 0
  api.defaults.adapter = async (config) => {
    if (config.url === '/auth/refresh') {
      expect(config.headers.get('X-FinTrack-CSRF')).toBe('1')
      expect(config.withCredentials).toBe(true)
      refresh++
      return { data: { user, access_token: 'renewed' } }
    }
    calls++
    if (config.headers.get('Authorization') !== 'Bearer renewed') return denied(config)
    return { data: user }
  }
  const results = await Promise.all([privateRequest(), privateRequest(), privateRequest()])
  expect(results.every((r) => r.data.id === user.id)).toBe(true)
  expect(refresh).toBe(1)
  expect(calls).toBe(6)
})

test('expired refresh clears private state without a renewal loop', async () => {
  const calls = []
  queryClient.setQueryData(['private'], user)
  api.defaults.adapter = (config) => {
    calls.push(config.url)
    return denied(config)
  }
  await expect(privateRequest()).rejects.toBeDefined()
  expect(calls).toEqual(['/users/me', '/auth/refresh'])
  expect(useAuthStore.getState()).toMatchObject({ user: null, access: null, expired: true })
  expect(queryClient.getQueryData(['private'])).toBeUndefined()
})

test('a second rejection after a successful rotation stops after one retry', async () => {
  let calls = 0
  api.defaults.adapter = async (config) => {
    calls++
    if (config.url === '/auth/refresh') return { data: { user, access_token: 'renewed' } }
    return denied(config)
  }
  await expect(privateRequest()).rejects.toBeDefined()
  expect(calls).toBe(3)
  expect(useAuthStore.getState().user).toBeNull()
})

test('changing the cookie owner cannot replay a financial write or retain private data', async () => {
  const writes = []
  queryClient.setQueryData(['finance', user.id, 'accounts'], ['Private savings'])
  api.defaults.adapter = async (config) => {
    if (config.url === '/auth/refresh') return { data: { user: { id: 'other' }, access_token: 'new' } }
    writes.push(config.headers.get('Authorization'))
    return denied(config)
  }
  await expect(api.post('/transfers', {}, { private: true })).rejects.toThrow('Account changed')
  expect(writes).toEqual(['Bearer old'])
  expect(useAuthStore.getState().user).toBeNull()
  expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
})

test('bootstrap restores once in memory, logout clears the account', async () => {
  clearSession()
  useAuthStore.setState({ ready: false })
  const calls = []
  api.defaults.adapter = async (config) => {
    calls.push(config.url)
    if (config.url === '/auth/config') return { data: { has_session: true, google_enabled: false } }
    return { data: { user, access_token: 'restored' } }
  }
  await Promise.all([restoreAuth(), restoreAuth()])
  expect(useAuthStore.getState().user).toEqual(user)
  expect(localStorage.length + sessionStorage.length).toBe(0)
  await authService.logout()
  expect(useAuthStore.getState().access).toBeNull()
  expect(calls).toEqual(['/auth/config', '/auth/refresh', '/auth/logout'])
})
