import { describe, expect, it } from 'vitest'
import fs from 'node:fs'
import path from 'node:path'

describe('workspace route allowlist', () => {
  it('includes receipts route prefix', () => {
    const src = fs.readFileSync(path.resolve(__dirname, '../routes/AppRoutes.jsx'), 'utf8')
    expect(src).toContain("'/receipts'")
    expect(src).toMatch(/WORKSPACE_PREFIXES[\s\S]*'\/receipts'/)
  })
})
