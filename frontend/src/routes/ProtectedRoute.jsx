import { useEffect } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { api } from '../services/api'

export default function ProtectedRoute() {
  const { ready, user } = useAuth()
  const { pathname } = useLocation()
  useEffect(() => {
    if (!user) return
    // Recheck a tab left open across expiry, account deactivation or remote logout.
    const recheck = () => {
      if (!document.hidden) api.get('/auth/me', { private: true }).catch(() => {})
    }
    const timer = window.setInterval(recheck, 5 * 60 * 1000)
    document.addEventListener('visibilitychange', recheck)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', recheck)
    }
  }, [user])
  if (!ready) return <p role="status" className="m-auto">Checking your session…</p>
  if (!user) return <Navigate to="/login" replace state={{ from: pathname }} />
  return <Outlet />
}
