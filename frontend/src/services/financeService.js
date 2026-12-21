import { api } from './api'

const p = (path) => api.get(path, { private: true }).then((r) => r.data)
const send = (method, path, data) => api.request({ method, url: path, data, private: true }).then((r) => r.data)

export const finance = {
  summary: (currency = 'INR') => p(`/finance/summary?currency=${currency}`),
  monthly: (currency = 'INR', months = 6) => p(`/finance/monthly-summary?currency=${currency}&months=${months}`),
  breakdown: (currency, group) => p(`/finance/breakdown?currency=${currency}&group_by=${group}`),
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
  createTransaction: (data, confirmed) => send('post', `/transactions${confirmed ? '?confirm_duplicate=true' : ''}`, data),
  updateTransaction: (id, data, confirmed) => send('patch', `/transactions/${id}${confirmed ? '?confirm_duplicate=true' : ''}`, data),
  voidTransaction: (id) => api.delete(`/transactions/${id}`, { private: true }).then((r) => r.data),

  transfers: (params = {}) => {
    const q = new URLSearchParams()
    if (params.page) q.set('page', params.page)
    if (params.page_size) q.set('page_size', params.page_size)
    const s = q.toString()
    return p(`/transfers${s ? `?${s}` : ''}`)
  },
  createTransfer: (data) => send('post', '/transfers', data),
  transfer: (id) => p(`/transfers/${id}`),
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
  receiptBlob: (id) => api.get(`/receipts/${id}/download`, {
    private: true, responseType: 'blob',
  }).then((response) => response.data),
  deleteReceipt: (id) => api.delete(`/receipts/${id}`, { private: true }).then((r) => r.data),

  budgets: (params = {}) => {
    const q = new URLSearchParams()
    if (params.include_archived) q.set('include_archived', 'true')
    if (params.currency) q.set('currency', params.currency)
    const s = q.toString()
    return p(`/budgets${s ? `?${s}` : ''}`)
  },
  budgetSummary: (currency = 'INR') => p(`/budgets/summary?currency=${currency}`),
  budget: (id) => p(`/budgets/${id}`),
  createBudget: (data) => send('post', '/budgets', data),
  updateBudget: (id, data) => send('patch', `/budgets/${id}`, data),
  archiveBudget: (id) => send('post', `/budgets/${id}/archive`),
  restoreBudget: (id) => send('post', `/budgets/${id}/restore`),
  budgetPeriods: (id) => p(`/budgets/${id}/periods`),
  budgetAllocations: (id) => p(`/budgets/${id}/allocations`),
  setBudgetAllocations: (id, allocations) => send('put', `/budgets/${id}/allocations`, { allocations }),
  rolloverBudget: (id) => send('post', `/budgets/${id}/rollover`),

  goals: (params = {}) => {
    const q = new URLSearchParams()
    if (params.include_archived) q.set('include_archived', 'true')
    const s = q.toString()
    return p(`/goals${s ? `?${s}` : ''}`)
  },
  goal: (id) => p(`/goals/${id}`),
  createGoal: (data) => send('post', '/goals', data),
  updateGoal: (id, data) => send('patch', `/goals/${id}`, data),
  archiveGoal: (id) => send('post', `/goals/${id}/archive`),
  restoreGoal: (id) => send('post', `/goals/${id}/restore`),
  pauseGoal: (id) => send('post', `/goals/${id}/pause`),
  resumeGoal: (id) => send('post', `/goals/${id}/resume`),
  completeGoal: (id) => send('post', `/goals/${id}/complete`),
  goalContributions: (id) => p(`/goals/${id}/contributions`),
  addGoalContribution: (id, data) => send('post', `/goals/${id}/contributions`, data),
}
