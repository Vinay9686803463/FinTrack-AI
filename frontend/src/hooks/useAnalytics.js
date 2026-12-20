import { useSearchParams } from 'react-router-dom'
import { getReport } from '../services/analyticsService'
import { useFinanceQuery } from './useFinance'

const fields = ['period', 'start_date', 'end_date', 'currency', 'interval', 'account_id', 'category_id']

export function useAnalytics(view) {
  const [params, setParams] = useSearchParams()
  const keys = view === 'dashboard' ? ['interval', 'currency'] : fields
  const filters = Object.fromEntries(keys.filter((key) => params.get(key)).map((key) => [key, params.get(key)]))
  const report = useFinanceQuery(['analytics', view, filters],
    ({ signal }) => getReport(view, filters, signal),
    { staleTime: 30000, retry: (count, error) => count < 1 && error.response?.status >= 500 })
  function update(changes) {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setParams(next)
  }
  return { report, filters, update, setParams }
}
