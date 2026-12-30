import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api, refreshSession } from '../services/api'
import { authService, restoreAuth } from '../services/authService'
import { consumeHandoff, handoffTab, startGoogleHandoff } from '../services/tabSession'
import { acceptSession, clearSession, queryClient, useAuthStore } from '../store/authStore'

const initialAdapter = api.defaults.adapter
const user = { id: 'owner', role: 'USER' }
const tabKey = 'a'.repeat(64)
const privateRequest = () => api.get('/users/me', { private: true })
const denied = (config) => Promise.reject({ config, response: { status: 401 } })

beforeEach(() => {
  acceptSession({ user, access_token: 'old' }, tabKey)
})
afterEach(() => {
  api.defaults.adapter = initialAdapter
  clearSession()
  vi.unstubAllGlobals()
  window.history.replaceState({}, '', '/')
})

function navigation(type, start = 1000, elapsed = 50) {
  vi.stubGlobal('performance', {
    timeOrigin: start, now: () => elapsed,
    getEntriesByType: () => [{ type }],
  })
}

test('three concurrent 401s share one refresh and retry with the replacement token', async () => {
  let refresh = 0
  let calls = 0
  api.defaults.adapter = async (config) => {
    if (config.url === '/auth/refresh') {
      expect(config.headers.get('X-FinTrack-CSRF')).toBe('1')
      expect(config.headers.get('X-FinTrack-Tab')).toBe(tabKey)
      expect(config.withCredentials).toBe(true)
      refresh++
      return { data: { user, access_token: 'renewed' } }
    }
    expect(config.headers.has('X-FinTrack-Tab')).toBe(false)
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
  expect(useAuthStore.getState()).toMatchObject({ user: null, access: null, tabKey: null, expired: true })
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

test('a new tab ignores a cookie hint and never attempts silent refresh', async () => {
  clearSession()
  useAuthStore.setState({ ready: false })
  api.defaults.adapter = vi.fn(async () => ({ data: { has_session: true, google_enabled: true } }))
  await restoreAuth()
  expect(useAuthStore.getState()).toMatchObject({ ready: true, google: true, user: null, access: null })
  await expect(refreshSession()).rejects.toThrow('Session ended')
  expect(api.defaults.adapter).toHaveBeenCalledTimes(1)
  expect(api.defaults.adapter.mock.calls[0][0].url).toBe('/auth/config')
})

test('password login keeps its tab key in memory even when Remember me is checked', async () => {
  clearSession()
  api.defaults.adapter = async () => ({
    data: { user, access_token: 'jwt' }, headers: { 'x-fintrack-tab': tabKey },
  })
  await authService.login({ remember_me: true })
  expect(useAuthStore.getState()).toMatchObject({ user, access: 'jwt', tabKey })
  expect(localStorage.length + sessionStorage.length).toBe(0)
  handoffTab(tabKey)
  expect(JSON.stringify(sessionStorage)).not.toContain('jwt')
  clearSession()
  expect(sessionStorage.length).toBe(0)
})

test('a reload consumes the handoff once and logout clears the account', async () => {
  clearSession()
  useAuthStore.setState({ ready: false })
  navigation('reload')
  handoffTab(tabKey)
  navigation('reload', 1040)
  const calls = []
  api.defaults.adapter = async (config) => {
    calls.push(config.url)
    if (config.url !== '/auth/logout') expect(config.headers.get('X-FinTrack-Tab')).toBe(tabKey)
    else expect(config.headers.get('Authorization')).toBe('Bearer restored')
    if (config.url === '/auth/config') return { data: { has_session: true, google_enabled: false } }
    return { data: { user, access_token: 'restored' } }
  }
  await Promise.all([restoreAuth(), restoreAuth()])
  expect(useAuthStore.getState().user).toEqual(user)
  expect(localStorage.length + sessionStorage.length).toBe(0)
  await authService.logout()
  expect(useAuthStore.getState()).toMatchObject({ access: null, tabKey: null })
  expect(calls).toEqual(['/auth/config', '/auth/refresh', '/auth/logout'])
})

test.each([
  ['navigate', 1051, 5],
  ['reload', 1051, 5],
  ['back_forward', 1040, 20],
  ['reload', 1040, 31_000],
])('rejects restored or stale storage for %s (start %i, elapsed %i)', (type, start, elapsed) => {
  navigation('navigate')
  handoffTab(tabKey)
  navigation(type, start, elapsed)
  expect(consumeHandoff()).toBeNull()
  expect(sessionStorage.length).toBe(0)
})

test('unavailable storage fails closed and does not prevent password login in memory', () => {
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('Blocked') })
  handoffTab(tabKey)
  expect(consumeHandoff()).toBeNull()
  expect(useAuthStore.getState().access).toBe('old')
})

test('Google requires an unexpired, successful callback in the initiating tab', () => {
  navigation('navigate')
  window.history.replaceState({}, '', '/auth/google/callback')
  expect(consumeHandoff()).toBeNull()
  startGoogleHandoff(tabKey)
  navigation('navigate', 3000)
  expect(consumeHandoff()).toBe(tabKey)
  expect(consumeHandoff()).toBeNull()
  startGoogleHandoff(tabKey)
  navigation('navigate', 304_000)
  expect(consumeHandoff()).toBeNull()
  for (const path of ['/dashboard', '/auth/google/callback?error=denied']) {
    window.history.replaceState({}, '', path)
    startGoogleHandoff(tabKey)
    expect(consumeHandoff()).toBeNull()
  }
})

test('late refresh after logout cannot reinstall a tab key or cached identity', async () => {
  let finish
  api.defaults.adapter = vi.fn(() => new Promise(resolve => { finish = resolve }))
  const pending = refreshSession()
  await vi.waitFor(() => expect(finish).toBeDefined())
  clearSession()
  finish({ data: { access_token: 'late', user } })
  await expect(pending).rejects.toThrow('Session ended')
  expect(useAuthStore.getState()).toMatchObject({ user: null, access: null, tabKey: null })
})
