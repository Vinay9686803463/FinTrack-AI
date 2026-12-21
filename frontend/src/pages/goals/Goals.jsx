import { Suspense } from 'react'

export default function Goals() {
  return (
    <Suspense fallback={<p role="status">Loading goals…</p>}>
      <div className="min-h-screen flex items-center justify-center">
        <p>Goals page</p>
      </div>
    </Suspense>
  )
}