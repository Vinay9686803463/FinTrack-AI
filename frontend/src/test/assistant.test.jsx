import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { useAuthStore } from '../store/authStore'
import Assistant from '../pages/assistant/Assistant'
import { finance } from '../services/financeService'

const baseStatus = {
  configured: true,
  provider: 'mock',
  model: 'mock-model',
  available: true,
  reason: null,
  consent_required: true,
  consent_granted: false,
  consented_at: null,
  daily_limit: 10,
  used_today: 2,
  remaining_today: 8,
}
const consentedStatus = { ...baseStatus, consent_granted: true }
const usage = { usage_date: '2026-12-25', request_count: 2, prompt_tokens: 0, response_tokens: 0 }
const conversations = [
  { id: 'c1', title: 'Budget chat', created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z' },
  { id: 'c2', title: 'Other chat', created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z' },
]
const messages = [
  { id: 'm1', role: 'USER', content: 'What is my income?', created_at: '2026-01-01T00:00:01Z' },
  { id: 'm2', role: 'ASSISTANT', content: '**Total income** is 150.\n\n- item <b>x</b>', created_at: '2026-01-01T00:00:02Z' },
]
const chatReply = {
  conversation: conversations[0],
  user_message: messages[0],
  assistant_message: messages[1],
}

function mockApis({ status: statusData = baseStatus, usageData = usage, conversationList = conversations, messageList = messages } = {}) {
  vi.spyOn(finance, 'aiStatus').mockResolvedValue(statusData)
  vi.spyOn(finance, 'aiUsage').mockResolvedValue(usageData)
  vi.spyOn(finance, 'aiConversations').mockResolvedValue(conversationList)
  vi.spyOn(finance, 'aiMessages').mockResolvedValue(messageList)
  vi.spyOn(finance, 'aiConsent').mockResolvedValue({ ...consentedStatus })
  vi.spyOn(finance, 'aiCreateConversation').mockResolvedValue({ id: 'c3', title: 'New chat', created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z' })
  vi.spyOn(finance, 'aiRenameConversation').mockResolvedValue({ id: 'c1', title: 'Renamed', created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z' })
  vi.spyOn(finance, 'aiDeleteConversation').mockResolvedValue({})
  vi.spyOn(finance, 'aiChat').mockResolvedValue(chatReply)
}

function renderAssistant() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <Assistant />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.restoreAllMocks()
})

test('the assistant page loads status, quota, conversations and messages', async () => {
  mockApis()
  renderAssistant()
  expect(await screen.findByText('Budget chat')).toBeVisible()
  expect(await screen.findByText('Usage today: 2 / 10 (remaining 8)')).toBeVisible()
  expect(await screen.findByText('What is my income?')).toBeVisible()
  expect(await screen.findByText('Total income')).toBeVisible()
  expect(screen.getByText(/<b>x<\/b>/)).toBeVisible()
})

test('conversation selection, rename and delete call the API', async () => {
  mockApis()
  renderAssistant()
  await screen.findByText('Budget chat')
  await userEvent.click(screen.getByText('Budget chat'))
  await userEvent.click(screen.getAllByRole('button', { name: 'Rename' })[0])
  const input = screen.getByLabelText('Conversation title')
  await userEvent.clear(input)
  await userEvent.type(input, 'Renamed')
  await userEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(finance.aiRenameConversation).toHaveBeenCalledWith('c1', 'Renamed')
  await userEvent.click(screen.getAllByRole('button', { name: 'Delete' })[0])
  expect(finance.aiDeleteConversation).toHaveBeenCalledWith('c1')
})

test('granting consent immediately reflects the successful server response', async () => {
  mockApis()
  renderAssistant()
  expect(await screen.findByText('Consent: Required before sending data to AI')).toBeVisible()
  await screen.findByText('Budget chat')
  await userEvent.click(screen.getByRole('button', { name: 'Grant consent' }))
  expect(finance.aiConsent).toHaveBeenCalledWith(true)
  expect(await screen.findByText('Consent: Granted')).toBeVisible()
})

test('the send button is disabled until consent and provider are available', async () => {
  mockApis({ status: { ...baseStatus, available: false } })
  renderAssistant()
  await screen.findByText('Budget chat')
  expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
  expect(screen.getByText('Grant consent to use the AI assistant.')).toBeVisible()
  expect(screen.getByText('AI provider is not configured. Normal financial features still work.')).toBeVisible()
})

test('sending a message calls the chat endpoint and renders the response safely', async () => {
  mockApis({ status: consentedStatus })
  renderAssistant()
  await screen.findByText('Budget chat')
  const area = screen.getByPlaceholderText('Ask about your finances...')
  await userEvent.type(area, 'What is my income?')
  await userEvent.click(screen.getByRole('button', { name: 'Send' }))
  expect(finance.aiChat).toHaveBeenCalledWith({ message: 'What is my income?', conversation_id: 'c1' })
  expect(await screen.findByText('Total income')).toBeVisible()
  expect(screen.getByText(/<b>x<\/b>/)).toBeVisible()
})

test('a provider failure shows the error and a retry control', async () => {
  mockApis({ status: consentedStatus })
  vi.spyOn(finance, 'aiChat').mockRejectedValue({ response: { data: { error: { message: 'AI is down' } } } })
  renderAssistant()
  await screen.findByText('Budget chat')
  const area = screen.getByPlaceholderText('Ask about your finances...')
  await userEvent.type(area, 'hello')
  await userEvent.click(screen.getByRole('button', { name: 'Send' }))
  expect(await screen.findByRole('button', { name: 'Retry' })).toBeVisible()
})

test('a messages load failure shows a retry control', async () => {
  mockApis()
  vi.spyOn(finance, 'aiMessages').mockRejectedValue(new Error('boom'))
  renderAssistant()
  expect(await screen.findByText('Could not load messages.')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Retry' })).toBeVisible()
})

test('daily limit locks the composer without hiding saved history', async () => {
  mockApis({ status: { ...consentedStatus, used_today: 10, remaining_today: 0 } })
  renderAssistant()
  expect(await screen.findByText(/Daily AI limit reached/)).toBeVisible()
  expect(screen.getByLabelText('Message')).toBeDisabled()
  expect(await screen.findByText('Total income')).toBeVisible()
  expect(finance.aiChat).not.toHaveBeenCalled()
})

test('assistant markdown cannot load remote images or render live links', async () => {
  mockApis({ messageList: [{ id: 'm', role: 'ASSISTANT', content: '[Read here](https://example.org) ![img](https://example.org/i)' }] })
  renderAssistant()
  expect(await screen.findByText('Read here')).toBeVisible()
  expect(screen.queryByRole('link')).toBeNull()
  expect(screen.queryByRole('img')).toBeNull()
})

test('a failed status request can be retried', async () => {
  mockApis({ status: consentedStatus })
  finance.aiStatus.mockRejectedValueOnce(new Error('offline'))
  renderAssistant()
  await userEvent.click(await screen.findByRole('button', { name: 'Retry status' }))
  expect(await screen.findByText('Consent: Granted')).toBeVisible()
  expect(screen.getByLabelText('Message')).toBeEnabled()
})

test('revocation updates the composer from the consent response and keeps past messages', async () => {
  mockApis({ status: consentedStatus })
  finance.aiConsent.mockResolvedValue(baseStatus)
  renderAssistant()
  await screen.findByText('Consent: Granted')
  await userEvent.click(screen.getByRole('button', { name: 'Revoke consent' }))
  expect(await screen.findByText(/Consent: Required/)).toBeVisible()
  expect(screen.getByLabelText('Message')).toBeDisabled()
  expect(screen.getByText('Total income')).toBeVisible()
  expect(finance.aiConsent).toHaveBeenCalledWith(false)
  expect(finance.aiChat).not.toHaveBeenCalled()
})

test('switching owners discards private drafts and selected conversations', async () => {
  const previous = useAuthStore.getState().user
  try {
    useAuthStore.setState({ user: { id: 'first' } })
    mockApis({ status: consentedStatus })
    renderAssistant()
    await userEvent.click(await screen.findByText('Other chat'))
    await userEvent.type(screen.getByLabelText('Message'), 'private draft')
    finance.aiConversations.mockResolvedValue([])
    finance.aiMessages.mockClear()
    act(() => useAuthStore.setState({ user: { id: 'second' } }))
    await screen.findByText('Consent: Granted')
    expect(screen.getByLabelText('Message')).toHaveValue('')
    expect(screen.queryByText('Other chat')).toBeNull()
    expect(finance.aiMessages).not.toHaveBeenCalled()
  } finally {
    act(() => useAuthStore.setState({ user: previous }))
  }
})
