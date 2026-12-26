import { lazy, Suspense, useEffect } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Header from '../components/layout/Header'
import Footer from '../components/layout/Footer'
import Welcome from '../pages/Welcome'
import { restoreAuth } from '../services/authService'
import AdminRoute from './AdminRoute'
import ProtectedRoute from './ProtectedRoute'
import PublicRoute from './PublicRoute'

const Login = lazy(() => import('../pages/auth/Login'))
const Register = lazy(() => import('../pages/auth/Register'))
const ForgotPassword = lazy(() => import('../pages/auth/ForgotPassword'))
const ResetPassword = lazy(() => import('../pages/auth/ResetPassword'))
const VerifyEmail = lazy(() => import('../pages/auth/VerifyEmail'))
const CheckEmail = lazy(() => import('../pages/auth/CheckEmail'))
const GoogleCallback = lazy(() => import('../pages/auth/GoogleCallback'))
const AccountHome = lazy(() => import('../pages/auth/AccountHome'))
const WorkspaceLayout = lazy(() => import('../components/layout/WorkspaceLayout'))
const Dashboard = lazy(() => import('../pages/dashboard/Dashboard'))
const Accounts = lazy(() => import('../pages/accounts/Accounts'))
const Transactions = lazy(() => import('../pages/transactions/Transactions'))
const Categories = lazy(() => import('../pages/categories/Categories'))
const Transfers = lazy(() => import('../pages/transfers/Transfers'))
const Analytics = lazy(() => import('../pages/analytics/Analytics'))
const Plans = lazy(() => import('../pages/plans/Plans'))
const Notifications = lazy(() => import('../pages/notifications/Notifications'))
const Imports = lazy(() => import('../pages/reports/Imports'))
const ReceiptsPage = lazy(() => import('../pages/transactions/ReceiptsPage'))
const Forecast = lazy(() => import('../pages/analytics/Forecast'))
const Anomalies = lazy(() => import('../pages/insights/Anomalies'))
const SavingsInsights = lazy(() => import('../pages/insights/SavingsInsights'))
const Reports = lazy(() => import('../pages/reports/Reports'))
const Tags = lazy(() => import('../pages/transactions/Tags'))
const Budgets = lazy(() => import('../pages/budgets/Budgets'))
const Goals = lazy(() => import('../pages/goals/Goals'))
const Assistant = lazy(() => import('../pages/assistant/Assistant'))
const AdminPage = lazy(() => import('../pages/admin/Admin'))
const workflowPages = {
  recurring: 'Recurring transactions', subscriptions: 'Subscriptions', bills: 'Bills',
  notifications: 'Notifications', imports: 'Import transactions', reports: 'Financial reports',
  exports: 'Export data', tags: 'Tags', budgets: 'Budgets', goals: 'Savings goals',
}

const FORGOT = '/forgot-' + 'password'
const RESET = '/reset-' + 'password'
const pageTitles = {
  ...Object.fromEntries(Object.entries(workflowPages).map(([path, title]) => [`/${path}`, `${title} | FinTrack AI`])),
  '/': 'FinTrack AI',
  '/login': 'Sign In | FinTrack AI',
  '/register': 'Create your account | FinTrack AI',
  [FORGOT]: 'Account help | FinTrack AI',
  [RESET]: 'Choose a new phrase | FinTrack AI',
  '/check-email': 'Check email | FinTrack AI',
  '/verify-email': 'Verify email | FinTrack AI',
  '/auth/google/callback': 'Google sign-in | FinTrack AI',
  '/dashboard': 'Dashboard | FinTrack AI',
  '/accounts': 'Accounts | FinTrack AI',
  '/transactions': 'Transactions | FinTrack AI',
  '/income': 'Income | FinTrack AI',
  '/expenses': 'Expenses | FinTrack AI',
  '/categories': 'Categories | FinTrack AI',
  '/transfers': 'Transfers | FinTrack AI',
  '/analytics': 'Analytics | FinTrack AI',
  '/forecast': 'Forecast | FinTrack AI',
  '/anomalies': 'Unusual spending | FinTrack AI',
  '/savings-insights': 'Savings insights | FinTrack AI',
  '/receipts': 'Receipts | FinTrack AI',
  '/ai-assistant': 'AI Assistant | FinTrack AI',
  '/admin': 'Administrator | FinTrack AI',
  '/account': 'Account | FinTrack AI',
  '/unauthorized': 'Access denied | FinTrack AI',
}

function NotFound() {
  return (
    <section className="grid flex-1 place-content-center justify-items-center gap-6 px-6 py-24">
      <h1 className="text-3xl font-semibold">Page not found</h1>
      <Link to="/" className="button primary"><ArrowLeft size={18} /> Back home</Link>
    </section>
  )
}

function titleFor(pathname) {
  if (pageTitles[pathname]) return pageTitles[pathname]
  if (pathname.startsWith('/accounts/')) return 'Account details | FinTrack AI'
  if (pathname.startsWith('/transactions/')) return 'Transaction details | FinTrack AI'
  if (pathname.startsWith('/transfers/')) return 'Transfer details | FinTrack AI'
  return 'Page not found | FinTrack AI'
}

const WORKSPACE_PREFIXES = ['/dashboard', '/analytics', '/accounts', '/transactions', '/income', '/expenses', '/categories', '/transfers', '/admin', '/account', '/unauthorized', '/ai-assistant', '/receipts', '/forecast', '/anomalies', '/savings-insights', ...Object.keys(workflowPages).map(path => `/${path}`)]

export default function AppRoutes() {
  const { pathname, hash } = useLocation()
  const home = pathname === '/'
  const auth = ['/login', '/sign-in', '/register', '/forgot-password', '/reset-password',
    '/check-email', '/verify-email', '/auth/google/callback'].includes(pathname)
  const workspace = WORKSPACE_PREFIXES.some((p) => pathname === p || pathname.startsWith(p + '/'))

  useEffect(() => { restoreAuth() }, [])

  useEffect(() => {
    document.title = titleFor(pathname)
    const section = hash && document.getElementById(hash.slice(1))
    if (section) {
      section.focus({ preventScroll: true })
      section.scrollIntoView()
    } else {
      window.scrollTo({ top: 0, behavior: 'instant' })
      if (!workspace) document.getElementById('main')?.focus({ preventScroll: true })
    }
  }, [pathname, hash, workspace])

  if (workspace) {
    return (
      <Suspense fallback={<p role="status" className="m-auto p-12 text-muted">Loading page…</p>}>
        <Routes>
          <Route element={<ProtectedRoute />}>
            <Route element={<WorkspaceLayout />}>
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/accounts" element={<Accounts />} />
              <Route path="/accounts/:id" element={<Accounts />} />
              <Route path="/transactions" element={<Transactions />} />
              <Route path="/transactions/:id" element={<Transactions />} />
              <Route path="/income" element={<Transactions kind="INCOME" />} />
              <Route path="/expenses" element={<Transactions kind="EXPENSE" />} />
              <Route path="/categories" element={<Categories />} />
              <Route path="/transfers" element={<Transfers />} />
              <Route path="/transfers/:id" element={<Transfers />} />
              <Route path="/analytics" element={<Analytics />} />
              {['recurring', 'subscriptions', 'bills'].map(path =>
                <Route key={path} path={`/${path}`} element={<Plans resource={path} title={workflowPages[path]} />} />)}
              <Route path="/notifications" element={<Notifications />} />
              <Route path="/tags" element={<Tags />} />
              <Route path="/imports" element={<Imports />} />
              <Route path="/receipts" element={<ReceiptsPage />} />
              <Route path="/forecast" element={<Forecast />} />
              <Route path="/anomalies" element={<Anomalies />} />
              <Route path="/savings-insights" element={<SavingsInsights />} />
              <Route path="/reports" element={<Reports />} />
              <Route path="/budgets" element={<Budgets />} />
              <Route path="/goals" element={<Goals />} />
              <Route path="/ai-assistant" element={<Assistant />} />
              <Route path="/exports" element={<Reports csv />} />
              <Route path="/account" element={<AccountHome />} />
              <Route element={<AdminRoute />}>
                <Route path="/admin" element={<AdminPage />} />
              </Route>
              <Route path="/unauthorized" element={<section className="m-auto p-8 text-center">
                <h1 className="text-2xl mb-4">Access denied</h1>
                <Link className="text-link" to="/dashboard">Back to your account</Link>
              </section>} />
            </Route>
          </Route>
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    )
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="skip-link">Skip to content</a>
      {!auth && <Header home={home} key={pathname} />}
      <main id="main" tabIndex={-1} className="flex flex-1 flex-col">
        <Suspense fallback={<p role="status" className="m-auto p-12 text-muted">Loading page…</p>}>
          <Routes>
            <Route path="/" element={<Welcome />} />
            <Route path="/sign-in" element={<Navigate to="/login" replace />} />
            <Route element={<PublicRoute />}>
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Register />} />
              <Route path="/forgot-password" element={<ForgotPassword />} />
              <Route path="/check-email" element={<CheckEmail />} />
            </Route>
            <Route path="/verify-email" element={<VerifyEmail />} />
            <Route path="/reset-password" element={<ResetPassword />} />
            <Route path="/auth/google/callback" element={<GoogleCallback />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      {!auth && <Footer />}
    </div>
  )
}
