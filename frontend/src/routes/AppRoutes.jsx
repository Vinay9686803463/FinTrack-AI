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
const FORGOT = '/forgot-' + 'password'
const RESET = '/reset-' + 'password'
const pageTitles = {
  '/': 'FinTrack AI',
  '/login': 'Sign In | FinTrack AI',
  '/register': 'Create your account | FinTrack AI',
  [FORGOT]: 'Account help | FinTrack AI',
  [RESET]: 'Choose a new phrase | FinTrack AI',
  '/check-email': 'Check email | FinTrack AI',
  '/verify-email': 'Verify email | FinTrack AI',
  '/auth/google/callback': 'Google sign-in | FinTrack AI',
  '/dashboard': 'My account | FinTrack AI',
  '/admin': 'Administrator | FinTrack AI',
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

export default function AppRoutes() {
  const { pathname, hash, key } = useLocation()
  const home = pathname === '/'
  const auth = ['/login', '/sign-in', '/register', '/forgot-password', '/reset-password',
    '/check-email', '/verify-email', '/auth/google/callback'].includes(pathname)

  useEffect(() => { restoreAuth() }, [])

  useEffect(() => {
    document.title = pageTitles[pathname] ?? 'Page not found | FinTrack AI'
    const section = hash && document.getElementById(hash.slice(1))
    if (section) {
      section.focus({ preventScroll: true })
      section.scrollIntoView()
    } else {
      window.scrollTo({ top: 0, behavior: 'instant' })
      if (key !== 'default') document.getElementById('main').focus({ preventScroll: true })
    }
  }, [pathname, hash, key])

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
            <Route element={<ProtectedRoute />}>
              <Route path="/dashboard" element={<AccountHome />} />
              <Route element={<AdminRoute />}>
                <Route path="/admin" element={<AccountHome admin />} />
              </Route>
              <Route path="/unauthorized" element={<section className="m-auto p-8 text-center">
                <h1 className="text-2xl mb-4">Access denied</h1>
                <Link className="text-link" to="/dashboard">Back to your account</Link>
              </section>} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      {!auth && <Footer />}
    </div>
  )
}
