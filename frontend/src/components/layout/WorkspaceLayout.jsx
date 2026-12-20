import { BarChart3, ArrowLeftRight, CircleDollarSign, LayoutDashboard, LogOut, Menu, Moon, Sun, Tags, Wallet, X } from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import Brand from '../common/Brand'
import { useAuth } from '../../hooks/useAuth'
import { authService } from '../../services/authService'
import { finance } from '../../services/financeService'
import '../../styles/workspace.css'

const links = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/accounts', label: 'Accounts', icon: Wallet },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/income', label: 'Income', icon: CircleDollarSign },
  { to: '/expenses', label: 'Expenses', icon: BarChart3 },
  { to: '/categories', label: 'Categories', icon: Tags },
  { to: '/transfers', label: 'Transfers', icon: ArrowLeftRight },
]

export default function WorkspaceLayout() {
  const [open, setOpen] = useState(false)
  const { user } = useAuth()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const settings = useQuery({ queryKey: ['settings'], queryFn: finance.settings, staleTime: 60000 })
  const theme = settings.data?.theme || 'DARK'

  const toggleTheme = useMutation({
    mutationFn: () => finance.updateSettings({ theme: theme === 'DARK' ? 'LIGHT' : 'DARK' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
  })

  async function logout() {
    try { await authService.logout() } finally {
      navigate('/login', { replace: true })
      toast.success('Signed out.')
    }
  }

  const nav = (
    <nav className="workspace-nav" aria-label="Workspace">
      {links.map(({ to, label, icon: Icon, end }) => (
        <NavLink key={to} to={to} end={end} className={({ isActive }) => `workspace-link${isActive ? ' active' : ''}`} onClick={() => setOpen(false)}>
          <Icon size={18} aria-hidden="true" />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  )

  return (
    <div className={`workspace ${theme === 'LIGHT' ? 'theme-light' : 'theme-dark'}`}>
      <a className="skip-link" href="#main">Skip to content</a>
      <aside className={`workspace-sidebar ${open ? 'open' : ''}`}>
        <div className="workspace-sidebar-top">
          <Brand />
          <button className="icon-button mobile-only" type="button" aria-label="Close menu" onClick={() => setOpen(false)}><X size={20} /></button>
        </div>
        {nav}
        <div className="workspace-sidebar-bottom">
          <button className="workspace-link" type="button" onClick={() => toggleTheme.mutate()} aria-label="Toggle theme">
            {theme === 'DARK' ? <Sun size={18} /> : <Moon size={18} />}
            <span>{theme === 'DARK' ? 'Light mode' : 'Dark mode'}</span>
          </button>
          <button className="workspace-link" type="button" onClick={logout}>
            <LogOut size={18} aria-hidden="true" />
            <span>Sign out</span>
          </button>
        </div>
      </aside>
      {open && <button className="workspace-overlay" aria-label="Close menu" onClick={() => setOpen(false)} />}
      <div className="workspace-main">
        <header className="workspace-header">
          <button className="icon-button mobile-only" type="button" aria-label="Open menu" onClick={() => setOpen(true)}><Menu size={20} /></button>
          <div className="workspace-header-title">
            <p className="workspace-eyebrow">FinTrack AI</p>
            <h2 className="workspace-greeting">Hello, {user?.full_name?.split(' ')[0] || 'there'}</h2>
          </div>
          <div className="workspace-user" aria-label="Signed in user">
            <span className="workspace-user-dot" aria-hidden="true" />
            <span className="workspace-user-name">{user?.email}</span>
          </div>
        </header>
        <main id="main" tabIndex={-1} className="workspace-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
