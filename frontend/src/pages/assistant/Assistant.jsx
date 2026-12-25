import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import ReactMarkdown from 'react-markdown'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'
import '../../styles/assistant.css'

const SUGGESTIONS = [
  'Summarize my spending this month.',
  'Which categories are driving my expenses?',
  'How am I doing against my budgets?',
  'What can I do to save more?',
]

function Bubble({ role, content }) {
  const mine = role === 'USER'
  return (
    <div
      className="panel"
      style={{ alignSelf: mine ? 'flex-end' : 'flex-start', maxWidth: 'min(760px, 100%)' }}
    >
      <p className="text-xs text-muted mb-2">{mine ? 'You' : 'FinTrack AI'}</p>
      <div className="assistant-markdown" data-role={role}>
        <ReactMarkdown>{content}</ReactMarkdown>
      </div>
    </div>
  )
}

export default function Assistant() {
  const qc = useQueryClient()

  const [draft, setDraft] = useState('')
  const [renameId, setRenameId] = useState(null)
  const [renameTitle, setRenameTitle] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const status = useQuery({ queryKey: ['ai-status'], queryFn: finance.aiStatus, retry: false })
  const usage = useQuery({ queryKey: ['ai-usage'], queryFn: finance.aiUsage, retry: false })
  const conversations = useQuery({ queryKey: ['ai-conversations'], queryFn: finance.aiConversations, retry: false })
  const activeId = selectedId ?? conversations.data?.[0]?.id ?? null
  const messages = useQuery({
    queryKey: ['ai-messages', activeId],
    queryFn: () => finance.aiMessages(activeId),
    enabled: !!activeId,
    retry: false,
  })

  const consent = useMutation({
    mutationFn: (granted) => finance.aiConsent(granted),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['ai-status'] })
      qc.invalidateQueries({ queryKey: ['ai-usage'] })
    },
    onError: (e) => toast.error(e.response?.data?.error?.message || 'Could not update consent.'),
  })
  const create = useMutation({
    mutationFn: () => finance.aiCreateConversation('New chat'),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ['ai-conversations'] })
      setSelectedId(c.id)
    },
  })
  const rename = useMutation({
    mutationFn: ({ id, title }) => finance.aiRenameConversation(id, title),
    onSuccess: () => {
      setRenameId(null)
      qc.invalidateQueries({ queryKey: ['ai-conversations'] })
    },
    onError: () => toast.error('Could not rename conversation.'),
  })
  const remove = useMutation({
    mutationFn: (id) => finance.aiDeleteConversation(id),
    onSuccess: (_, id) => {
      qc.invalidateQueries({ queryKey: ['ai-conversations'] })
      if (activeId === id) setSelectedId(null)
    },
    onError: () => toast.error('Could not delete conversation.'),
  })
  const send = useMutation({
    mutationFn: (message) => finance.aiChat({ message, conversation_id: activeId }),
    onSuccess: (data) => {
      setDraft('')
      setSelectedId(data.conversation.id)
      qc.invalidateQueries({ queryKey: ['ai-conversations'] })
      qc.invalidateQueries({ queryKey: ['ai-messages', data.conversation.id] })
      qc.invalidateQueries({ queryKey: ['ai-status'] })
      qc.invalidateQueries({ queryKey: ['ai-usage'] })
    },
    onError: (e) => toast.error(e.response?.data?.error?.message || 'AI request failed.'),
  })

  const consented = !!status.data?.consent_granted
  const available = !!status.data?.available
  const usageSummary = usage.data
    ? {
      request_count: usage.data.request_count,
      daily_limit: status.data?.daily_limit ?? 0,
      remaining: Math.max((status.data?.daily_limit ?? 0) - (usage.data?.request_count ?? 0), 0),
    }
    : {
      request_count: status.data?.used_today ?? 0,
      daily_limit: status.data?.daily_limit ?? 0,
      remaining: status.data?.remaining_today ?? 0,
    }
  const canSend = consented && available && !!draft.trim() && !send.isPending && !create.isPending

  return (
    <div className="space-y-6">
      <div className="page-head">
        <div>
          <h1 className="page-title">AI Assistant</h1>
          <p className="page-sub">Ask questions about your own FinTrack data. Suggestions are informational, not financial advice.</p>
        </div>
        <button className="btn" onClick={() => create.mutate()} disabled={create.isPending}>New chat</button>
      </div>

      <div className="assistant-grid">
        <aside className="panel space-y-3" aria-label="Conversations">
          <h2 className="text-base font-semibold">Conversations</h2>
          {conversations.isLoading && <p className="text-sm text-muted">Loading conversations…</p>}
          {!conversations.isLoading && (conversations.data || []).length === 0 && <p className="text-sm text-muted">No conversations yet.</p>}
          <div className="space-y-2">
            {(conversations.data || []).map((c) => (
              <div key={c.id} className={`panel ${activeId === c.id ? 'ring-1' : ''}`}>
                {renameId === c.id ? (
                  <div className="flex gap-2">
                    <input
                      className="input"
                      value={renameTitle}
                      onChange={(e) => setRenameTitle(e.target.value)}
                      aria-label="Conversation title"
                    />
                    <button className="btn" onClick={() => rename.mutate({ id: c.id, title: renameTitle })}>Save</button>
                    <button className="btn" onClick={() => setRenameId(null)}>Cancel</button>
                  </div>
                ) : (
                  <button className="text-left w-full" onClick={() => setSelectedId(c.id)}>{c.title}</button>
                )}
                <div className="flex gap-2 mt-2 text-sm">
                  <button className="text-link" onClick={() => { setRenameId(c.id); setRenameTitle(c.title) }}>Rename</button>
                  <button className="text-link" onClick={() => remove.mutate(c.id)}>Delete</button>
                </div>
              </div>
            ))}
          </div>
        </aside>

        <section className="panel space-y-4" aria-label="Chat">
          <div className="flex flex-wrap gap-3 items-center justify-between">
            <div>
              <p className="text-sm text-muted">Status: {status.isLoading ? 'Loading…' : (available ? 'Configured' : 'Unavailable')}</p>
              <p className="text-sm text-muted">Consent: {consented ? 'Granted' : 'Required before sending data to AI'}</p>
              <p className="text-sm text-muted">Usage today: {usageSummary.request_count} / {usageSummary.daily_limit} (remaining {usageSummary.remaining})</p>
            </div>
            <div className="flex gap-2">
              <button className="btn" onClick={() => consent.mutate(true)} disabled={consent.isPending || consented}>Grant consent</button>
              <button className="btn" onClick={() => consent.mutate(false)} disabled={consent.isPending || !consented}>Revoke consent</button>
            </div>
          </div>
          {!available && <p role="status" className="text-sm text-muted">AI provider is not configured. Normal financial features still work.</p>}
          {!consented && <p role="status" className="text-sm text-muted">Grant consent to use the AI assistant.</p>}

          <div className="flex flex-wrap gap-2" aria-label="Suggested questions">
            {SUGGESTIONS.map((q) => <button key={q} className="btn" onClick={() => setDraft(q)}>{q}</button>)}
          </div>

          <div className="space-y-3" style={{ minHeight: 240, display: 'flex', flexDirection: 'column' }}>
            {messages.isLoading && activeId && <p role="status" className="text-sm text-muted">Loading messages…</p>}
            {messages.isError && (
              <p role="alert" className="text-sm text-muted">
                Could not load messages.{' '}
                <button className="text-link" onClick={() => messages.refetch()}>Retry</button>
              </p>
            )}
            {(messages.data || []).map((m) => <Bubble key={m.id} role={m.role} content={m.content} />)}
            {send.isPending && <p role="status" className="text-sm text-muted">FinTrack AI is thinking…</p>}
          </div>

          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (draft.trim()) send.mutate(draft.trim()) }}>
            <label className="block">
              <span className="text-sm text-muted">Message</span>
              <textarea
                className="input"
                rows={4}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Ask about your finances..."
                disabled={!consented || !available}
              />
            </label>
            <div className="flex gap-2">
              <button className="btn" type="submit" disabled={!canSend}>Send</button>
              {send.isError && (
                <button
                  className="btn"
                  type="button"
                  onClick={() => { if (draft.trim()) send.mutate(draft.trim()) }}
                >
                  Retry
                </button>
              )}
            </div>
          </form>
          <p className="text-xs text-muted">FinTrack AI uses your account data only after consent. It can make mistakes; verify important numbers in the app.</p>
        </section>
      </div>
    </div>
  )
}
