import { api } from './api'
import { read as workflowRead } from './workflows'

const p = (path) => api.get(path, { private: true }).then((r) => r.data)
const send = (method, path, data, options) => api.request({ ...options, method, url: path, data, private: true }).then((r) => r.data)
// Provider calls can run for up to 120 seconds plus upload and response time.
const providerOptions = { timeout: 150000 }

async function read(path, params, signal) {
  // A transient StrictMode mount can be cancelled in the same turn.
  await Promise.resolve()
  signal?.throwIfAborted()
  return workflowRead(path, params, signal)
}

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
  allReceipts: () => p('/receipts'),
  uploadReceipt: async (transactionId, file) => {
    const form = new FormData()
    form.append('file', file)
    const res = await api.post(`/transactions/${transactionId}/receipts`, form, {
      private: true,
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return res.data
  },
  uploadReceiptStandalone: async (file, transactionId) => {
    const form = new FormData()
    form.append('file', file)
    const res = await api.post('/receipts/upload', form, {
      private: true,
      params: transactionId ? { transaction_id: transactionId } : {},
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return res.data
  },
  receiptBlob: (id) => api.get(`/receipts/${id}/download`, {
    private: true, responseType: 'blob',
  }).then((response) => response.data),
  extractReceipt: (id, useAi = false) => send('post', `/receipts/${id}/extract${useAi ? '?use_ai=true' : ''}`, {}, providerOptions),
  reviewReceipt: (id, data) => send('patch', `/receipts/${id}/review`, data),
  confirmReceipt: (id, data) => send('post', `/receipts/${id}/confirm`, data),
  deleteReceipt: (id) => api.delete(`/receipts/${id}`, { private: true }).then((r) => r.data),

  budgets: (params, signal) => read('/budgets', params, signal),
  budgetSummary: (currency = 'INR', signal) => read('/budgets/summary', { currency }, signal),
  budget: (id, signal) => read(`/budgets/${id}`, {}, signal),
  createBudget: (data) => send('post', '/budgets', data),
  updateBudget: (id, data) => send('patch', `/budgets/${id}`, data),
  archiveBudget: (id) => send('post', `/budgets/${id}/archive`),
  restoreBudget: (id) => send('post', `/budgets/${id}/restore`),
  budgetPeriods: (id, page = 1, signal) => read(`/budgets/${id}/periods`, { page }, signal),
  budgetComparison: (id, signal) => read(`/budgets/${id}/comparison`, {}, signal),
  budgetAllocations: (id, signal) => read(`/budgets/${id}/allocations`, {}, signal),
  setBudgetAllocations: (id, allocations) => send('put', `/budgets/${id}/allocations`, { allocations }),
  rolloverBudget: (id, period_end) => send('post', `/budgets/${id}/rollover`, { period_end }),

  goals: (params, signal) => read('/goals', params, signal),
  goalSummary: (currency = 'INR', signal) => read('/goals/summary', { currency }, signal),
  goal: (id, signal) => read(`/goals/${id}`, {}, signal),
  createGoal: (data) => send('post', '/goals', data),
  updateGoal: (id, data) => send('patch', `/goals/${id}`, data),
  archiveGoal: (id) => send('post', `/goals/${id}/archive`),
  restoreGoal: (id) => send('post', `/goals/${id}/restore`),
  pauseGoal: (id) => send('post', `/goals/${id}/pause`),
  resumeGoal: (id) => send('post', `/goals/${id}/resume`),
  completeGoal: (id) => send('post', `/goals/${id}/complete`),
  goalContributions: (id, page = 1, signal) => read(`/goals/${id}/contributions`, { page }, signal),
  addGoalContribution: (id, data) => send('post', `/goals/${id}/contributions`, data),

  aiStatus: () => p('/ai/status'),

  anomalies: (currency = 'INR', signal) => read('/anomaly/user', { currency }, signal),
  anomalyHistory: (signal) => read('/anomaly/history', {}, signal),
  generateAnomalies: (currency = 'INR') => send('post', `/anomaly/generate?currency=${encodeURIComponent(currency)}`),
  acknowledgeAnomaly: (id, currency) => review('/anomaly', id, 'acknowledge', currency),
  dismissAnomaly: (id, currency) => review('/anomaly', id, 'dismiss', currency),

  recommendations: (currency = 'INR', minPriority, signal) =>
    read('/savings-recs', { currency, ...(minPriority ? { min_priority: minPriority } : {}) }, signal),
  recommendationHistory: (signal) => read('/savings-recs/history', {}, signal),
  generateRecommendations: (currency = 'INR') => send('post', `/savings-recs/generate?currency=${encodeURIComponent(currency)}`),
  acknowledgeRecommendation: (id, currency) => review('/savings-recs', id, 'acknowledge', currency),
  dismissRecommendation: (id, currency) => review('/savings-recs', id, 'dismiss', currency),

  forecastSummary: (params = {}) => {
    const q = new URLSearchParams()
    if (params.months) q.set('months', params.months)
    if (params.currency) q.set('currency', params.currency)
    if (params.method) q.set('method', params.method)
    if (params.account_id) q.set('account_id', params.account_id)
    if (params.category_id) q.set('category_id', params.category_id)
    const s = q.toString()
    return p(`/forecast/summary${s ? `?${s}` : ''}`)
  },
  forecastBacktest: (params = {}) => {
    const q = new URLSearchParams()
    if (params.currency) q.set('currency', params.currency)
    if (params.method) q.set('method', params.method)
    if (params.window) q.set('window', params.window)
    if (params.account_id) q.set('account_id', params.account_id)
    if (params.category_id) q.set('category_id', params.category_id)
    const s = q.toString()
    return p(`/forecast/backtest${s ? `?${s}` : ''}`)
  },
  aiUsage: () => p('/ai/usage'),
  aiConsent: (granted) => send('post', '/ai/consent', { granted }),
  aiConversations: () => p('/ai/conversations'),
  aiCreateConversation: (title) => send('post', '/ai/conversations', { title }),
  aiRenameConversation: (id, title) => send('patch', `/ai/conversations/${id}`, { title }),
  aiDeleteConversation: (id) => api.delete(`/ai/conversations/${id}`, { private: true }).then((r) => r.data),
  aiMessages: (id) => p(`/ai/conversations/${id}/messages`),
  aiChat: (data) => send('post', '/ai/chat', data, providerOptions),

  categorizePreview: (data) => send('post', '/ai/categorize/preview', data),
  categorizeTransaction: (transactionId) => read('/ai/categorize', { transaction_id: transactionId }),
  categorizeBulk: (transaction_ids) => send('post', '/ai/categorize/bulk', { transaction_ids }),
  acceptCategories: (categories) => send('post', '/ai/categorize/accept-bulk', { categories }),
  acceptCategorization: (transaction_id) => send('post', '/ai/categorize/accept', { transaction_id }),
  rejectCategorization: (transaction_id) => send('post', '/ai/categorize/reject', { transaction_id }),
  merchantPreferences: () => p('/ai/merchant-preferences'),
  setMerchantPreference: (data) => send('post', '/ai/merchant-preferences', data),
  deleteMerchantPreference: (merchant) => api.delete('/ai/merchant-preferences', { private: true, params: { merchant } }).then((r) => r.data),
}

function review(path, id, action, currency = 'INR') {
  return send('post', `${path}/${encodeURIComponent(id)}/${action}?currency=${encodeURIComponent(currency)}`)
}
