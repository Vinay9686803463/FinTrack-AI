import { lazy, Suspense, useEffect } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Header from '../components/layout/Header'
import Footer from '../components/layout/Footer'
import Welcome from '../pages/Welcome'

const AuthPage = lazy(() => import('../pages/auth/AuthPage'))
const pageTitles = {
  '/': 'FinTrack AI',
  '/sign-in': 'Sign In | FinTrack AI',
  '/register': 'Create your account | FinTrack AI',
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
      <Header home={home} key={pathname} />
      <main id="main" tabIndex={-1} className="flex flex-1 flex-col">
        <Suspense fallback={<p role="status" className="m-auto p-12 text-muted">Loading page…</p>}>
          <Routes>
            <Route path="/" element={<Welcome />} />
            <Route path="/sign-in" element={<AuthPage key="sign-in" />} />
            <Route path="/login" element={<Navigate to="/sign-in" replace />} />
            <Route path="/register" element={<AuthPage key="register" registering />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      <Footer />
    </div>
  )
}
