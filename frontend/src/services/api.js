import axios from 'axios'
import { acceptSession, clearSession, useAuthStore } from '../store/authStore'

export function resolveApiBaseURL(configured, isDev) {
  const value = (configured || '').trim() || (isDev ? 'http://localhost:8001/api/v1' : '/api/v1')
  return value.replace(/\/$/, '')
}

export const baseURL = resolveApiBaseURL(import.meta.env.VITE_API_BASE_URL, import.meta.env.DEV)
export const api = axios.create({
  baseURL,
  withCredentials: true,
  timeout: 12000,
  headers: { Accept: 'application/json' },
})

api.interceptors.request.use((config) => {
  if (!config.url.startsWith('/') || config.url.startsWith('//')) throw new Error('Invalid API path')
  if (config.method !== 'get') config.headers.set('X-FinTrack-CSRF', '1')
  const { access, generation } = useAuthStore.getState()
  if ((config.private || config.url === '/auth/logout') && access) {
    config.headers.set('Authorization', `Bearer ${access}`)
    config.generation = generation
  }
  return config
})

let refreshing
export function refreshSession(tabKey = useAuthStore.getState().tabKey) {
  if (refreshing) return refreshing
  const { generation, user } = useAuthStore.getState()
  const rotate = async () => {
    if (!tabKey || generation !== useAuthStore.getState().generation) throw new Error('Session ended')
    const { data } = await api.post('/auth/refresh', null, { headers: { 'X-FinTrack-Tab': tabKey } })
    if (generation !== useAuthStore.getState().generation) throw new Error('Session ended')
    // Never replay private writes under a different owner.
    if (user && data.user.id !== user.id) throw new Error('Account changed')
    acceptSession(data, tabKey)
    return data
  }
  // Serialize rotations even if a browser cloned an in-flight navigation.
  refreshing = (navigator.locks ? navigator.locks.request('fintrack-ai:refresh', rotate) : rotate())
    .catch((error) => {
      if (generation === useAuthStore.getState().generation) clearSession({ expired: Boolean(user) || error.response?.status === 401 })
      throw error
    })
    .finally(() => { refreshing = null })
  return refreshing
}

api.interceptors.response.use(undefined, async (error) => {
  const config = error.config
  const state = useAuthStore.getState()
  if (error.response?.status !== 401 || !config?.private || config.generation !== state.generation) throw error
  if (config.retried) {
    clearSession({ expired: true })
    throw error
  }
  config.retried = true
  if (config.headers.get('Authorization') === `Bearer ${state.access}`) await refreshSession()
  if (config.generation !== useAuthStore.getState().generation) throw error
  return api.request(config)
})

export async function getHealth({ signal }) {
  const { data } = await api.get('/health', { signal, timeout: 5000 })
  if (data?.status !== 'healthy' || !data.service || !data.version) {
    throw new Error('Unexpected health response')
  }
  return data
}
