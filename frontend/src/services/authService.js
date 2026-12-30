import { api, refreshSession } from './api'
import { consumeHandoff, responseTabKey, startGoogleHandoff } from './tabSession'
import { acceptSession, clearSession, useAuthStore } from '../store/authStore'

let startup
export function restoreAuth() {
  if (useAuthStore.getState().ready) return Promise.resolve()
  if (!startup) {
    const tabKey = consumeHandoff()
    const headers = tabKey ? { 'X-FinTrack-Tab': tabKey } : {}
    startup = api.get('/auth/config', { headers }).then(({ data }) => {
      useAuthStore.setState({ google: data.google_enabled })
      if (tabKey && data.has_session && !useAuthStore.getState().ready) return refreshSession(tabKey)
    }).catch(() => {
      // Missing API or cookie: public pages remain usable and sign-in can be retried.
    }).finally(() => {
      useAuthStore.setState({ ready: true })
      startup = null
    })
  }
  return startup
}

async function beginGoogle(path, data, config) {
  const { generation } = useAuthStore.getState()
  const response = await api.post(path, data, config)
  if (generation !== useAuthStore.getState().generation) return
  const url = new URL(response.data.url)
  if (url.origin !== 'https://accounts.google.com') throw new Error('Invalid Google URL')
  startGoogleHandoff(responseTabKey(response))
  window.location.assign(url.href)
}

export const authService = {
  googleLogin: () => beginGoogle('/auth/google'),
  linkGoogle: (data) => beginGoogle('/auth/google/link', data, { private: true }),
  register: (data) => api.post('/auth/register', data),
  forgot: (data) => api.post('/auth/forgot-password', data),
  resend: (data) => api.post('/auth/resend-verification', data),
  verify: (token) => api.post('/auth/verify-email', { token }),
  async reset(data) {
    await api.post('/auth/reset-password', data)
    clearSession({ broadcast: true })
  },
  async login(data) {
    const { generation } = useAuthStore.getState()
    const result = await api.post('/auth/login', data)
    if (generation === useAuthStore.getState().generation) {
      acceptSession(result.data, responseTabKey(result))
    }
  },
  _logoutPending: false,
  async logout() {
    if (this._logoutPending) return
    this._logoutPending = true
    try {
      await api.post('/auth/logout')
      clearSession({ broadcast: true })
    } finally {
      this._logoutPending = false
    }
  },
  admin: async () => (await api.get('/auth/admin-check', { private: true })).data,
}

export function authError(error) {
  const status = error.response?.status
  if (status === 429) return 'Too many attempts. Please wait before trying again.'
  if (status === 422) return 'Check your details and choose a less common passphrase.'
  if ([400, 401, 403].includes(status)) return error.response.data?.error?.message || 'Please check your details.'
  return 'We couldn’t reach the sign-in service. Please try again.'
}
