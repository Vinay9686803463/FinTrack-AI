import { Link, Navigate, useSearchParams } from 'react-router-dom'
import AuthLayout from '../../components/auth/AuthLayout'
import { useAuth } from '../../hooks/useAuth'

export default function GoogleCallback() {
  const { user, ready } = useAuth()
  const [params] = useSearchParams()
  if (!ready) return <p role="status" className="m-auto">Completing Google sign-in…</p>
  if (user && !params.has('error')) return <Navigate to="/dashboard" replace />
  return (
    <AuthLayout title="Google sign-in didn’t finish" description="Try again, or sign in with your password to link an existing account.">
      <Link className="text-link" to="/login">Back to sign in</Link>
    </AuthLayout>
  )
}
