// Neither a JWT nor a refresh cookie goes into Web Storage. The extra key is
// kept in memory except for a one-time handoff between documents in this tab.
const HANDOFF = 'fintrack-ai:tab-handoff'
const CALLBACK = '/auth/google/callback'
const validKey = (key) => typeof key === 'string' && /^[A-Za-z0-9_-]{64}$/.test(key)
const now = () => performance.timeOrigin + performance.now()

export function responseTabKey(response) {
  const key = response.headers['x-fintrack-tab']
  if (!validKey(key)) throw new Error('Missing tab key')
  return key
}

export function forgetHandoff() {
  try {
    sessionStorage.removeItem(HANDOFF)
  } catch {
    // Storage can be disabled. A future document must sign in again.
  }
}

export function startGoogleHandoff(key) {
  // A full-page provider round trip needs a separate, time-limited exception.
  // Do not leave the site if this tab cannot store the pending flow.
  sessionStorage.setItem(HANDOFF, JSON.stringify({ key, at: now(), google: true }))
}

export function handoffTab(key) {
  if (!key) return
  try {
    // Account linking already saved a new key for the Google callback.
    if (!sessionStorage.getItem(HANDOFF)) {
      sessionStorage.setItem(HANDOFF, JSON.stringify({ key, at: now() }))
    }
  } catch {
    // Missing handoff fails closed; no logout request is needed on tab close.
  }
}

export function consumeHandoff() {
  try {
    const raw = sessionStorage.getItem(HANDOFF)
    if (!raw) return null
    sessionStorage.removeItem(HANDOFF)
    const { key, at, google } = JSON.parse(raw)
    const type = performance.getEntriesByType('navigation')[0]?.type
    const age = now() - at
    if (!validKey(key) || !Number.isFinite(at) || !Number.isFinite(age) || age < 0 || document.wasDiscarded) return null
    if (google) {
      return type === 'navigate' && age <= 300_000 && location.pathname === CALLBACK &&
        !new URLSearchParams(location.search).has('error') ? key : null
    }
    // A reload or same-tab navigation starts BEFORE the old document's
    // pagehide. Reopening a saved tab starts AFTER it, even if storage survived.
    if (window.navigation?.activation && !window.navigation.activation.from) return null
    if (!['reload', 'navigate'].includes(type) || performance.timeOrigin > at || age > 30_000) return null
    return key
  } catch {
    return null
  }
}
