import { ArrowLeftRight, BarChart3, Bot, CircleDollarSign, LayoutDashboard, LineChart, LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, Tags, Wallet, X, Banknote, Target, TrendingUp } from 'lucide-react'
import { Bell, CalendarClock, FileDown, FileSpreadsheet, FileText, PiggyBank, ReceiptText, Repeat, ShieldAlert, Tag } from 'lucide-react'
import { Fragment, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import NotificationBell from './NotificationBell'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { financeError, useFinanceQuery } from '../../hooks/useFinance'
import toast from 'react-hot-toast'
import Brand from '../common/Brand'
import { useAuth } from '../../hooks/useAuth'
import { authService } from '../../services/authService'
import { finance } from '../../services/financeService'
import { useAuthStore } from '../../store/authStore'
import '../../styles/workspace.css'

const links = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/analytics', label: 'Analytics', icon: LineChart },
  { to: '/accounts', label: 'Accounts', icon: Wallet, group: 'Money' },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/income', label: 'Income', icon: CircleDollarSign },
  { to: '/expenses', label: 'Expenses', icon: BarChart3 },
  { to: '/categories', label: 'Categories', icon: Tags },
  { to: '/transfers', label: 'Transfers', icon: ArrowLeftRight },
  { to: '/tags', label: 'Tags', icon: Tag },
  { to: '/recurring', label: 'Recurring', icon: Repeat, group: 'Planning' },
  { to: '/subscriptions', label: 'Subscriptions', icon: CalendarClock },
  { to: '/bills', label: 'Bills', icon: ReceiptText },
  { to: '/budgets', label: 'Budgets', icon: Banknote },
  { to: '/goals', label: 'Savings Goals', icon: Target },
  { to: '/notifications', label: 'Notifications', icon: Bell },
  { to: '/forecast', label: 'Forecast', icon: TrendingUp, group: 'Insights' },
  { to: '/anomalies', label: 'Unusual spending', icon: ShieldAlert },
  { to: '/savings-insights', label: 'Savings insights', icon: PiggyBank },
  { to: '/receipts', label: 'Receipts', icon: FileSpreadsheet, group: 'Data & reports' },
  { to: '/imports', label: 'Import CSV', icon: FileSpreadsheet },
  { to: '/exports', label: 'Export CSV', icon: FileDown },
  { to: '/reports', label: 'Reports', icon: FileText },
  { to: '/ai-assistant', label: 'AI Assistant', icon: Bot },
  { to: '/admin', label: 'Admin', icon: ShieldAlert, admin: true },
]

const THEME_KEY = 'ft.theme'

function resolveLight(theme) {
  if (theme === 'LIGHT') return true
  if (theme === 'DARK') return false
  return typeof window !== 'undefined' && window.matchMedia('(prefers-color-scheme: light)').matches
}

export default function WorkspaceLayout() {
  const menu = useRef(null)
  const main = useRef(null)
  const signingOut = useRef(false)
  const { pathname } = useLocation()
  const [leaving, setLeaving] = useState(false)
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('ft.sidebar') === 'collapsed')
  const { user } = useAuth()
  const navigate = useNavigate()
  const client = useQueryClient()
  const owner = useAuthStore((s) => s.user?.id)
  const settings = useFinanceQuery(['settings'], finance.settings)
  const [themeOverride, setThemeOverride] = useState(() => localStorage.getItem(THEME_KEY))
  const theme = themeOverride || settings.data?.theme || 'SYSTEM'
  const light = resolveLight(theme)
  const [savingTheme, setSavingTheme] = useState(false)

  useEffect(() => {
    if (settings.data?.theme) localStorage.setItem(THEME_KEY, settings.data.theme)
  }, [settings.data?.theme])

  async function toggleTheme() {
    const next = light ? 'DARK' : 'LIGHT'
    const prev = theme
    setThemeOverride(next)
    localStorage.setItem(THEME_KEY, next)
    setSavingTheme(true)
    try {
      const updated = await finance.updateSettings({ theme: next })
      client.setQueryData(['finance', owner, 'settings'], (old) => ({ ...(old || {}), ...(updated || {}), theme: next }))
    } catch {
      setThemeOverride(prev === next ? null : prev)
      localStorage.setItem(THEME_KEY, prev || 'SYSTEM')
      toast.error('Could not save theme preference.')
    } finally {
      setSavingTheme(false)
    }
  }
  useEffect(() => {
    const wide = matchMedia('(min-width: 861px)')
    const closeOnDesktop = () => {
      if (wide.matches) menu.current?.close()
    }
    wide.addEventListener('change', closeOnDesktop)
    return () => wide.removeEventListener('change', closeOnDesktop)
  }, [])
  useEffect(() => {
    main.current.focus({ preventScroll: true })
    window.scrollTo({ top: 0, behavior: 'instant' })
  }, [pathname])

  function toggleSidebar() {
    setCollapsed((value) => {
      const next = !value
      localStorage.setItem('ft.sidebar', next ? 'collapsed' : 'open')
      return next
    })
  }

  async function logout(event) {
    if (signingOut.current) return
    signingOut.current = true
    if (event?.currentTarget) event.currentTarget.disabled = true
    setLeaving(true)
    try {
      await authService.logout()
      navigate('/login', { replace: true })
      toast.success('Signed out.')
    } catch {
      signingOut.current = false
      if (event?.currentTarget) event.currentTarget.disabled = false
      setLeaving(false)
      toast.error('Sign out failed. Check your connection and try again.')
    }
  }

  const nav = (
    <nav className="workspace-nav" aria-label="Workspace">
      {links.filter(item => !item.admin || user?.role === 'ADMIN').map(({ to, label, icon: Icon, end, group }) => (
        <Fragment key={to}>
        {group && <p className="nav-section">{group}</p>}
        <NavLink aria-label={label} title={label} to={to} end={end} className={({ isActive }) => `workspace-link${isActive ? ' active' : ''}`} onClick={() => menu.current.close()}>
          <Icon size={18} aria-hidden="true" />
          <span>{label}</span>
        </NavLink>
        </Fragment>
      ))}
    </nav>
  )

  const sidebar = (
    <>
      <div className="workspace-sidebar-top">
        <Brand />
        <button className="icon-button mobile-only" type="button" aria-label="Close menu" onClick={() => menu.current.close()}><X size={20} /></button>
      </div>
      {nav}
      <div className="workspace-sidebar-bottom">
        <button className="workspace-link sidebar-collapse" type="button" onClick={toggleSidebar} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-pressed={collapsed}>
          {collapsed ? <PanelLeftOpen size={18} aria-hidden="true" /> : <PanelLeftClose size={18} aria-hidden="true" />}
          <span>{collapsed ? 'Expand sidebar' : 'Collapse sidebar'}</span>
        </button>
        <button className="workspace-link" aria-label={light ? 'Dark mode' : 'Light mode'} type="button" disabled={savingTheme} onClick={() => { if (!savingTheme) void toggleTheme() }}>
          {light ? <Moon size={18} /> : <Sun size={18} />}
          <span>{light ? 'Dark mode' : 'Light mode'}</span>
        </button>
        <button className="workspace-link" aria-label="Sign out" type="button" disabled={leaving} onClick={logout}>
          <LogOut size={18} aria-hidden="true" />
          <span>Sign out</span>
        </button>
      </div>
    </>
  )
  return (
    <div className={`workspace ${light ? 'theme-light' : 'theme-dark'}${collapsed ? ' sidebar-collapsed' : ''}`}>
      <a className="skip-link" href="#main">Skip to content</a>
      <aside className="workspace-sidebar">{sidebar}</aside>
      <dialog ref={menu} aria-label="Workspace menu" className="workspace-menu"
        onClick={(event) => { if (event.target === menu.current && event.clientX > menu.current.offsetWidth) menu.current.close() }}>
        {sidebar}
      </dialog>
      <div className="workspace-main">
        <header className="workspace-header">
          <button className="icon-button mobile-only" type="button" aria-label="Open menu" aria-haspopup="dialog" onClick={() => menu.current.showModal()}><Menu size={20} /></button>
          <div className="workspace-header-title">
            <p className="workspace-eyebrow">FinTrack AI</p>
            <p className="workspace-greeting">Hello, {user?.full_name?.split(' ')[0] || 'there'}</p>
          </div>
          <Link to="/account" className="workspace-user workspace-user-link" title="Account settings">
            <span className="workspace-user-dot" aria-hidden="true" />
            <span className="workspace-user-name">{user?.email}</span>
          </Link>
          <div className="workspace-header-actions">
            <NotificationBell />
            <button className="btn btn-signout" type="button"
              aria-label={leaving ? 'Signing out' : 'Sign Out'} aria-busy={leaving}
              disabled={leaving} onClick={logout}>
              <LogOut size={18} aria-hidden="true" />
              <span className="btn-signout-text">{leaving ? 'Signing out…' : 'Sign Out'}</span>
            </button>
          </div>
        </header>
        <main id="main" tabIndex={-1} className="workspace-content" ref={main}>
          {settings.isError && <div className="row" role="alert" style={{ marginBottom: 12 }}>
            <span>Could not load preferences. {financeError(settings.error)}</span>
            <button type="button" className="btn btn-secondary" onClick={() => settings.refetch()}>Retry</button>
          </div>}
          <Outlet context={settings.data} />
        </main>
      </div>
    </div>
  )
}
