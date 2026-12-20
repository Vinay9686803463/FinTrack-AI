import { api } from './api'

const p = (path) => api.get(path, { private: true }).then((r) => r.data)
const send = (method, path, data) => api.request({ method, url: path, data, private: true }).then((r) => r.data)

export const finance = {
  summary: (currency = 'INR') => p(`/finance/summary?currency=${currency}`),
  monthly: (currency = 'INR', months = 6) => p(`/finance/monthly-summary?currency=${currency}&months=${months}`),
  breakdown: (currency = 'INR', kind = 'EXPENSE') => p(`/finance/breakdown?currency=${currency}&kind=${kind}`),
  settings: () => p('/finance/settings'),
  updateSettings: (data) => send('patch', '/finance/settings', data),

  accounts: () => p('/accounts'),
  account: (id) => p(`/accounts/${id}`),
  createAccount: (data) => send('post', '/accounts', data),
  updateAccount: (id, data) => send('patch', `/accounts/${id}`, data),
  archiveAccount: (id) => send('post', `/accounts/${id}/archive`),
  restoreAccount: (id) => send('post', `/accounts/${id}/restore`),

  categories: (params = {}) => {
    const q = new URLSearchParams()
    if (params.kind) q.set('kind', params.kind)
    if (params.include_archived) q.set('include_archived', 'true')
    const s = q.toString()
    return p(`/categories${s ? `?${s}` : ''}`)
  },
  createCategory: (data) => send('post', '/categories', data),
  updateCategory: (id, data) => send('patch', `/categories/${id}`, data),
  archiveCategory: (id) => send('post', `/categories/${id}/archive`),
  restoreCategory: (id) => send('post', `/categories/${id}/restore`),

  transactions: (params = {}) => {
    const q = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v === undefined || v === null || v === '') return
      q.set(k, String(v))
    })
    const s = q.toString()
    return p(`/transactions${s ? `?${s}` : ''}`)
  },
  transaction: (id) => p(`/transactions/${id}`),
  createTransaction: (data) => send('post', '/transactions', data),
  updateTransaction: (id, data) => send('patch', `/transactions/${id}`, data),
  voidTransaction: (id) => api.delete(`/transactions/${id}`, { private: true }).then((r) => r.data),

  transfers: (params = {}) => {
    const q = new URLSearchParams()
    if (params.page) q.set('page', params.page)
    if (params.page_size) q.set('page_size', params.page_size)
    const s = q.toString()
    return p(`/transfers${s ? `?${s}` : ''}`)
  },
  createTransfer: (data) => send('post', '/transfers', data),
  reverseTransfer: (id) => send('post', `/transfers/${id}/reverse`),

  receipts: (transactionId) => p(`/transactions/${transactionId}/receipts`),
  uploadReceipt: async (transactionId, file) => {
    const form = new FormData()
    form.append('file', file)
    const res = await api.post(`/transactions/${transactionId}/receipts`, form, {
      private: true,
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return res.data
  },
  downloadReceipt: async (id, filename) => {
    const res = await api.get(`/receipts/${id}/download`, { private: true, responseType: 'blob' })
    const url = URL.createObjectURL(res.data)
    const a = document.createElement('a')
    a.href = url
    a.download = filename || 'receipt'
    a.click()
    URL.revokeObjectURL(url)
  },
  deleteReceipt: (id) => api.delete(`/receipts/${id}`, { private: true }).then((r) => r.data),
}
