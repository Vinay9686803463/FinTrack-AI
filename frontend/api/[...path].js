/* global process */
export const config = { runtime: 'edge' }

const HOP_BY_HOP = new Set([
  'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
  'te', 'trailer', 'transfer-encoding', 'upgrade', 'host', 'content-length'
])

function backendOrigin() {
  const value = (
    process.env.BACKEND_ORIGIN ||
    process.env.FINTRACK_BACKEND_ORIGIN ||
    'https://fin-track-ai-backend-vert.vercel.app'
  ).trim().replace(/\/$/, '')
  try {
    const url = new URL(value)
    if (url.protocol !== 'https:' && url.protocol !== 'http:') return ''
    return url.origin
  } catch {
    return ''
  }
}

export default async function handler(request) {
  const origin = backendOrigin()
  if (!origin) return new Response('Backend origin not configured', { status: 503 })

  const incoming = new URL(request.url)
  const path = incoming.pathname.replace(/^\/api\/backend/, '/api')
  const target = new URL(path + incoming.search, origin)

  const headers = new Headers()
  for (const [key, value] of request.headers.entries()) {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value)
  }
  // Optional server-side protection bypass (never exposed to browser).
  const bypass = process.env.VERCEL_AUTOMATION_BYPASS_SECRET
  if (bypass) headers.set('x-vercel-protection-bypass', bypass)

  const init = {
    method: request.method,
    headers,
    redirect: 'manual',
  }
  if (!['GET', 'HEAD'].includes(request.method)) init.body = request.body

  const response = await fetch(target, init)
  const out = new Headers()
  for (const [key, value] of response.headers.entries()) {
    if (!HOP_BY_HOP.has(key.toLowerCase())) out.set(key, value)
  }
  return new Response(response.body, { status: response.status, headers: out })
}
