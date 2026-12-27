import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { resolveApiBaseURL } from '../services/api'

const here = path.dirname(fileURLToPath(import.meta.url))
const frontend = path.resolve(here, '../..')
const root = path.resolve(frontend, '..')
const read = (relative) => fs.readFileSync(path.resolve(root, relative), 'utf8')

describe('Step 10 deployment configuration', () => {
  it('never falls back to localhost in a production build', () => {
    expect(resolveApiBaseURL('', false)).toBe('/api/v1')
    expect(resolveApiBaseURL('  ', false)).toBe('/api/v1')
    expect(resolveApiBaseURL('', true)).toBe('http://localhost:8001/api/v1')
    expect(resolveApiBaseURL('https://app.fintrack.dev/api/v1/', false)).toBe('https://app.fintrack.dev/api/v1')
    expect(read('frontend/.env.production.example')).toContain('VITE_API_BASE_URL=/api/v1')
    expect(read('frontend/.env.production.example')).not.toContain('localhost')
  })

  it('configures same-site API proxy, SPA fallback and cache/security headers', () => {
    const config = JSON.parse(read('frontend/vercel.json'))
    expect(config.framework).toBe('vite')
    const api = config.rewrites.find((rule) => rule.source === '/api/:path*')
    expect(api.destination).toMatch(/^https:\/.+\/api\/:path\*$/)
    expect(config.rewrites.some((rule) => rule.destination === '/index.html')).toBe(true)
    expect(config.headers.some((entry) => entry.headers.some((h) => h.value.includes('immutable')))).toBe(true)
    const security = config.headers.flatMap((entry) => entry.headers)
    const csp = security.find((header) => header.key === 'Content-Security-Policy').value
    expect(csp).toContain("default-src 'self'")
    expect(csp).toContain('frame-src')
    expect(csp).toContain('blob:')
    expect(security.some((header) => header.key === 'Strict-Transport-Security')).toBe(true)
  })

  it('keeps production routes lazily split and backend deployment config safe', () => {
    const routes = read('frontend/src/routes/AppRoutes.jsx')
    for (const page of ['Dashboard', 'Accounts', 'Transactions', 'Plans', 'Assistant', 'Admin']) {
      expect(routes).toMatch(new RegExp(`lazy\\(\\(\\) => import\\([^)]*${page}`))
    }
    const backend = JSON.parse(read('backend/vercel.json'))
    expect(backend.framework).toBe('fastapi')
    expect(backend.functions['main.py'].maxDuration).toBeGreaterThan(0)
    expect(backend.schedules['fintrack-due-tasks'].path).toBe('/api/v1/tasks/run')
    expect(backend.schedules['fintrack-due-tasks'].requestMethod).toBe('POST')
    expect(read('backend/.env.production.example')).toContain('APP_ENV=production')
    expect(read('backend/.env.production.example')).toContain('RECEIPT_STORAGE_BACKEND=s3')
    expect(read('backend/.env.production.example')).toContain('COOKIE_SECURE=true')
  })
})
