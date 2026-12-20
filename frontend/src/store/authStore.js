import { QueryClient } from '@tanstack/react-query'
import { create } from 'zustand'

export const queryClient = new QueryClient()
export const useAuthStore = create(() => ({
  user: null, access: null, ready: false, google: false, expired: false, generation: 0,
}))

export function acceptSession({ user, access_token }) {
  useAuthStore.setState({ user, access: access_token, ready: true, expired: false })
}

const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('fintrack-ai:session') : null

export function clearSession({ broadcast = false, expired = false } = {}) {
  queryClient.clear()
  useAuthStore.setState(({ generation }) => ({
    user: null, access: null, ready: true, generation: generation + 1, expired,
  }))
  if (broadcast) channel?.postMessage('logout')
}

if (channel) channel.onmessage = ({ data }) => {
  if (data === 'logout') clearSession()
}
