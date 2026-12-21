import { Suspense } from 'react'

export default function Budgets() {
  return (
    <Suspense fallback={<p role="status">Loading budgets…</p>}>
      <div className="min-h-screen flex items-center justify-center">
        <p>Budgets page</p>
      </div>
    </Suspense>
  )
}