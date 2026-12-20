import { useQuery } from '@tanstack/react-query'
import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { authService } from '../services/authService'

export default function AdminRoute() {
  const { user } = useAuth()
  const check = useQuery({
    queryKey: ['admin-check', user.id], queryFn: authService.admin, retry: false, enabled: user.role === 'ADMIN',
  })
  if (user.role !== 'ADMIN' || check.isError) return <Navigate to="/unauthorized" replace />
  if (check.isPending) return <p role="status" className="m-auto">Checking access…</p>
  return <Outlet />
}
