import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { useAuthStore } from '../store/authStore'

export function useFinanceQuery(key, queryFn, options) {
  const owner = useAuthStore((state) => state.user?.id)
  return useQuery({
    queryKey: ['finance', owner, ...key], queryFn, retry: false, staleTime: 15000,
    // Focus refetches can detach in-progress editor controls and abort in-flight reads.
    refetchOnWindowFocus: false, networkMode: 'always', ...options,
  })
}

export function financeError(error) {
  const status = error.response?.status
  if (status === 404) return 'Record not found.'
  if (status === 422) return 'Check the required fields, dates and amount precision.'
  if (status === 429) return 'Too many requests. Try again in a minute.'
  return error.response?.data?.error?.message || 'Could not complete the request. Try again.'
}

export function useFinanceMutation(mutationFn, message, onSavedOrOptions) {
  return useScopedFinanceMutation([], mutationFn, message, onSavedOrOptions)
}

function normalizeMutationOptions(onSavedOrOptions) {
  if (typeof onSavedOrOptions === 'function') return { onSaved: onSavedOrOptions, invalidate: null }
  return {
    onSaved: onSavedOrOptions?.onSaved,
    invalidate: Object.prototype.hasOwnProperty.call(onSavedOrOptions || {}, 'invalidate')
      ? onSavedOrOptions.invalidate
      : null,
  }
}

export function useScopedFinanceMutation(key, mutationFn, message, onSavedOrOptions) {
  const { onSaved, invalidate } = normalizeMutationOptions(onSavedOrOptions)
  const client = useQueryClient()
  const generation = useAuthStore((state) => state.generation)
  const owner = useAuthStore((state) => state.user?.id)
  const current = () => useAuthStore.getState().generation === generation
  const submitting = useRef(false)
  const mutation = useMutation({
    mutationFn, networkMode: 'always', retry: false,
    onSuccess: async (result) => {
      if (!current()) return
      const scopes = (invalidate === null ? [key] : invalidate).map((k) => ({ queryKey: ['finance', owner, ...k] }))
      // Invalidation alone can reuse a pending first read from before the write.
      if (scopes.length) {
        await Promise.all(scopes.map((scope) => client.cancelQueries(scope)))
        if (!current()) return
        await Promise.all(scopes.map((scope) => client.invalidateQueries(scope)))
        if (!current()) return
      }
      if (message) toast.success(message)
      onSaved?.(result)
    },
    onError: (error) => { if (current()) toast.error(financeError(error)) },
    onSettled: () => { submitting.current = false },
  })
  function submit(data) {
    if (submitting.current || !current()) return
    submitting.current = true
    mutation.mutate(data)
  }
  return { submit, busy: mutation.isPending, error: mutation.error }
}

// Keep the same key on a network retry, but give a changed or completed draft a new one.
export function useRequestKey() {
  const last = useRef(null)
  return (draft) => {
    const body = JSON.stringify(draft)
    if (!draft) { last.current = null; return }
    if (body !== last.current?.body) last.current = { body, key: crypto.randomUUID() }
    return { ...draft, idempotency_key: last.current.key }
  }
}

export function useEditor(startOpen) {
  const [editing, setEditing] = useState(startOpen ? {} : null)
  const trigger = useRef(null)
  function open(item, button) {
    // Disabling the opener clears document.activeElement before the form mounts.
    trigger.current = button
    setEditing(item)
  }
  useEffect(() => {
    if (!editing) {
      trigger.current?.focus()
      trigger.current = null
    }
  }, [editing])
  return { editing, open, dismiss: () => setEditing(null) }
}
