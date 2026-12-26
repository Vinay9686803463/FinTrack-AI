import { api } from './api'

export function queryString(filters = {}) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item !== '' && item != null) params.append(key, item)
    }
  }
  return params.toString()
}

export function read(path, filters, signal) {
  const query = queryString(filters)
  return api.get(query ? `${path}?${query}` : path, { private: true, signal }).then(r => r.data)
}

export function write(path, data, method = 'post') {
  return api.request({ url: path, private: true, method, data, timeout: 60000 }).then(r => r.data)
}

export async function download(path, filters, signal) {
  try {
    const response = await api.get(`${path}?${queryString(filters)}`, {
      signal, private: true, responseType: 'blob', timeout: 60000,
    })
    const filename = /filename="(fintrack-[a-z-]+\.(?:csv|pdf|xlsx))"/.exec(response.headers['content-disposition'])?.[1]
    const fallback = path.includes('xlsx') ? 'fintrack-export.xlsx' : path === '/reports/pdf' ? 'fintrack-report.pdf' : 'fintrack-export.csv'
    return { blob: response.data, filename: filename || fallback }
  } catch (error) {
    if (error.response?.data instanceof Blob) {
      error.response.data = await error.response.data.text().then(JSON.parse).catch(() => null)
    }
    throw error
  }
}
