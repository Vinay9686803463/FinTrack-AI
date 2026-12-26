export function accessReason(status) {
  if (!status) return 'Checking AI access…'
  if (!status.available) return 'AI provider is not configured. Normal financial features still work.'
  if (!status.consent_granted) return 'Grant consent to use the AI assistant.'
  if (!(status.remaining_today > 0)) return 'Daily AI limit reached. Requests reset at midnight UTC.'
  return ''
}

export function requestFailure(error) {
  switch (error?.response?.status) {
    case 403: return 'Check AI consent before trying again.'
    case 429: return 'Request limit reached. Check your usage and try again later.'
    case 400:
    case 422: return 'Please rephrase or shorten your question.'
    default: return 'Unable to get an AI response. Your draft is saved on this page.'
  }
}
