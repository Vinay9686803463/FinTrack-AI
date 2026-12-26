import { useAuthStore } from '../../store/authStore'
import { accessReason, requestFailure } from './access'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import ReactMarkdown from 'react-markdown'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'
import '../../styles/assistant.css'

const SUGGESTIONS = [
  'Summarize my spending this month.',
  'Compare my income and expenses by currency.',
  'What is my all-time net income?',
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
        <ReactMarkdown disallowedElements={['img', 'a']} unwrapDisallowed>{content}</ReactMarkdown>
      </div>
    </div>
  )
}

export default function Assistant() {
  const owner = useAuthStore(state => state.user?.id)
  const generation = useAuthStore(state => state.generation)
  return <SessionChat key={`${owner}:${generation}`} owner={owner} generation={generation} />
}

function SessionChat({ owner, generation }) {
  const qc = useQueryClient()
  const scope = ['finance', owner]

  const [draft, setDraft] = useState('')
  const [renameId, setRenameId] = useState(null)
  const [renameTitle, setRenameTitle] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const status = useQuery({ queryKey: [...scope, 'ai-status'], queryFn: finance.aiStatus, retry: false })

  const conversations = useQuery({ queryKey: [...scope, 'ai-conversations'], queryFn: finance.aiConversations, retry: false })
  const activeId = selectedId ?? conversations.data?.[0]?.id ?? null
  const messages = useQuery({
    queryKey: [...scope, 'ai-messages', activeId],
    queryFn: () => finance.aiMessages(activeId),
    enabled: !!activeId,
    retry: false,
  })

  const consent = useMutation({
    mutationFn: (granted) => finance.aiConsent(granted),
    onSuccess: async updated => {
      // A pending status GET must not restore the previous consent after revocation.
      const queryKey = [...scope, 'ai-status']
      await qc.cancelQueries({ queryKey })
      const session = useAuthStore.getState()
      if (session.generation !== generation || session.user?.id !== owner) return
      qc.setQueryData(queryKey, updated)
    },
    onError: () => toast.error('Could not update consent.'),
  })
  const create = useMutation({
    onError: () => toast.error('Could not start a conversation.'),
    mutationFn: () => finance.aiCreateConversation('New chat'),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: [...scope, 'ai-conversations'] })
      setSelectedId(c.id)
    },
  })
  const rename = useMutation({
    mutationFn: ({ id, title }) => finance.aiRenameConversation(id, title),
    onSuccess: () => {
      setRenameId(null)
      qc.invalidateQueries({ queryKey: [...scope, 'ai-conversations'] })
    },
    onError: () => toast.error('Could not rename conversation.'),
  })
  const remove = useMutation({
    mutationFn: (id) => finance.aiDeleteConversation(id),
    onSuccess: (_, id) => {
      qc.invalidateQueries({ queryKey: [...scope, 'ai-conversations'] })
      if (activeId === id) setSelectedId(null)
    },
    onError: () => toast.error('Could not delete conversation.'),
  })
  const send = useMutation({
    mutationFn: (message) => finance.aiChat({ message, conversation_id: activeId }),
    onSuccess: (data) => {
      setDraft('')
      setSelectedId(data.conversation.id)
      qc.invalidateQueries({ queryKey: [...scope, 'ai-conversations'] })
      qc.invalidateQueries({ queryKey: [...scope, 'ai-messages', data.conversation.id] })
      qc.invalidateQueries({ queryKey: [...scope, 'ai-status'] })

    },
    onError: () => qc.invalidateQueries({ queryKey: [...scope, 'ai-status'] }),
  })

  const consented = !!status.data?.consent_granted
  const available = !!status.data?.available
  const reason = accessReason(status.data)
  const locked = !!reason || status.isError || consent.isPending || send.isPending || create.isPending
  const canSend = !locked && !!draft.trim()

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
          {conversations.isError && <p role="alert">Conversation history unavailable. <button onClick={() => conversations.refetch()}>Retry history</button></p>}
          {!conversations.isError && !conversations.isLoading && (conversations.data || []).length === 0 && <p className="text-sm text-muted">No conversations yet.</p>}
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
              {status.data && <p className="text-sm text-muted" aria-live="polite">Usage today: {status.data.used_today} / {status.data.daily_limit} (remaining {status.data.remaining_today})</p>}
            </div>
            <div className="flex gap-2">
              <button className="btn" onClick={() => consent.mutate(true)} disabled={!status.data || consent.isPending || consented}>Grant consent</button>
              <button className="btn" onClick={() => consent.mutate(false)} disabled={consent.isPending || !consented}>Revoke consent</button>
            </div>
          </div>
          {status.isError && <div role="alert">Could not check AI access. <button className="text-link" onClick={() => status.refetch()}>Retry status</button></div>}
          {status.data && !available && <p role="status" className="text-sm text-muted">AI provider is not configured. Normal financial features still work.</p>}
          <p className="muted">Consent allows Gemini to receive your question and account summaries by currency. Optional AI categorization can share merchant names, descriptions and category names. Receipt images and PDFs require a separate confirmation. A failed provider request can count toward your daily limit. Revoking consent keeps existing chats.</p>
          {available && consented && reason && <p role="status">{reason}</p>}
          {status.data && !consented && <p role="status" className="text-sm text-muted">Grant consent to use the AI assistant.</p>}

          <div className="flex flex-wrap gap-2" aria-label="Suggested questions">
            {SUGGESTIONS.map((q) => <button key={q} className="btn" disabled={send.isPending} onClick={() => setDraft(q)}>{q}</button>)}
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

          {send.isError && <p role="alert">{requestFailure(send.error)}</p>}
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (canSend) send.mutate(draft.trim()) }}>
            <label className="block">
              <span className="text-sm text-muted">Message</span>
              <textarea
                className="input"
                rows={4}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Ask about your finances..."
                maxLength={4000} disabled={locked}
              />
            </label>
            <div className="flex gap-2">
              <button className="btn" type="submit" disabled={!canSend}>Send</button>
              {send.isError && (
                <button
                  className="btn"
                  type="button" disabled={!canSend}
                  onClick={() => { if (canSend) send.mutate(draft.trim()) }}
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
