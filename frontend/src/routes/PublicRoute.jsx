import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

export default function PublicRoute() {
  const { ready, user } = useAuth()
  const { state } = useLocation()
  if (!ready) return <p role="status" className="m-auto">Checking your session…</p>
  if (user) return <Navigate to={state?.from === '/admin' ? '/admin' : '/dashboard'} replace />
  return <Outlet />
}
