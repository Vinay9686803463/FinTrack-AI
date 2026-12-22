import { useState } from 'react'
import { useOutletContext, useSearchParams } from 'react-router-dom'
import { finance } from '../services/financeService'
import { todayISO } from '../utils/money'
import { useEditor, useFinanceQuery } from './useFinance'

export function usePlanningSummary(kind, currency) {
  return useFinanceQuery([kind, 'summary', currency], ({ signal }) =>
    finance[`${kind}Summary`](currency, signal))
}

export function useBudgetComparison(id) {
  return useFinanceQuery(['budget', id, 'comparison'], ({ signal }) =>
    finance.budgetComparison(id, signal))
}

export function useBudgetAllocations(id) {
  return useFinanceQuery(['budget', id, 'allocations'], ({ signal }) =>
    finance.budgetAllocations(id, signal))
}

export function usePlanning(kind) {
  const settings = useOutletContext()
  const [params, setParams] = useSearchParams()
  const [page, setPage] = useState(1)
  const [showArchived, setShowArchived] = useState(false)
  const editor = useEditor()
  const currency = settings?.currency || 'INR'
  const today = settings?.today || todayISO(settings?.timezone)
  const summary = usePlanningSummary(kind, currency)
  const filters = { page, include_archived: showArchived }
  const id = params.get('id')
  const list = useFinanceQuery([kind, 'list', filters], ({ signal }) =>
    finance[`${kind}s`](filters, signal), { enabled: !id })
  const valid = /^[\da-f]{8}(-[\da-f]{4}){3}-[\da-f]{12}$/i.test(id)
  const detail = useFinanceQuery([kind, 'detail', id], ({ signal }) =>
    finance[kind](id, signal), { enabled: valid })
  function open(event, mode, item) {
    editor.open({ mode, item }, event.currentTarget)
  }
  function toggleArchived(event) {
    setPage(1)
    setShowArchived(event.target.checked)
  }
  function select(key) {
    setParams(key ? { id: key } : {}, { preventScrollReset: true })
  }
  return { currency, today, summary, list, page, setPage, showArchived, toggleArchived,
    id, valid, detail, select, open, editing: editor.editing, close: editor.dismiss }
}
