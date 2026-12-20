import axios from 'axios'

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8001/api/v1',
  timeout: 5000,
  headers: { Accept: 'application/json' },
})

export async function getHealth({ signal }) {
  const { data } = await api.get('/health', { signal })
  if (data?.status !== 'healthy' || !data.service || !data.version) {
    throw new Error('Unexpected health response')
  }
  return data
}
