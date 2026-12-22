import { read } from '../services/workflows'
import { useFinanceQuery } from './useFinance'

export function useWorkflow(path, filters = {}, options) {
  return useFinanceQuery([path, filters], async ({ signal }) => {
    // Avoid issuing an HTTP request for a transient mount cancelled in this turn.
    await Promise.resolve()
    signal.throwIfAborted()
    return read(path, filters, signal)
  }, options)
}

export function useChoices() {
  const accounts = useWorkflow('/accounts')
  const categories = useWorkflow('/categories', { include_archived: true })
  return { accounts, categories }
}

export function useUnreadPreview(options) {
  return useWorkflow('/notifications', { unread_only: true, page_size: 4 }, options)
}
