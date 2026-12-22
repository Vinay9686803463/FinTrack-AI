import { api, baseURL, refreshSession } from './api'
import { acceptSession, clearSession, useAuthStore } from '../store/authStore'

let startup
export function restoreAuth() {
  if (useAuthStore.getState().ready) return Promise.resolve()
  if (!startup) {
    startup = api.get('/auth/config').then(({ data }) => {
      useAuthStore.setState({ google: data.google_enabled })
      if (data.has_session && !useAuthStore.getState().ready) return refreshSession()
    }).catch(() => {
      // Missing API or cookie: public pages remain usable and sign-in can be retried.
    }).finally(() => {
      useAuthStore.setState({ ready: true })
      startup = null
    })
  }
  return startup
}

export const authService = {
  googleURL: `${baseURL}/auth/google`,
  register: (data) => api.post('/auth/register', data),
  forgot: (data) => api.post('/auth/forgot-password', data),
  resend: (data) => api.post('/auth/resend-verification', data),
  verify: (token) => api.post('/auth/verify-email', { token }),
  async reset(data) {
    await api.post('/auth/reset-password', data)
    clearSession({ broadcast: true })
  },
  async login(data) {
    const { data: result } = await api.post('/auth/login', data)
    acceptSession(result)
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
  async linkGoogle(data) {
    const { data: result } = await api.post('/auth/google/link', data, { private: true })
    const url = new URL(result.url)
    if (url.origin !== 'https://accounts.google.com') throw new Error('Invalid Google URL')
    window.location.assign(url.href)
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
