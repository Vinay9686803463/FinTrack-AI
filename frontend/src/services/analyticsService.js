import { api } from './api'

export async function getReport(view, params, signal) {
  // A route can unmount before Axios dispatches (including Strict Mode probes).
  await Promise.resolve()
  signal.throwIfAborted()
  const { data } = await api.get(`/analytics/${view}`, { params, private: true, signal })
  return data
}
