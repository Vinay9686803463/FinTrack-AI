import { ArrowLeft, ArrowRight, Menu, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTour } from '../../store/tour'
import Brand from '../common/Brand'

function Navigation() {
  const [expanded, setExpanded] = useState(false)
  const toggle = useRef(null)
  const showTour = useTour((state) => state.show)

  function closeMenu() {
    if (expanded) toggle.current.focus()
    setExpanded(false)
  }

  return (
    <nav
      aria-label="Primary"
      onKeyDown={(event) => { if (event.key === 'Escape') closeMenu() }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setExpanded(false)
      }}
    >
      <button
        className="icon-button md:hidden"
        ref={toggle}
        type="button"
        aria-label={expanded ? 'Close navigation' : 'Open navigation'}
        aria-controls="navigation"
        aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}
      >
        {expanded ? <X /> : <Menu />}
      </button>
      <div id="navigation" className={`nav-links ${expanded ? 'flex' : 'hidden'} md:flex`}>
        <Link to="/" aria-current="page" onClick={closeMenu}>Overview</Link>
        <Link to="/#features" onClick={closeMenu}>Features</Link>
        <button type="button" aria-haspopup="dialog" onClick={() => { closeMenu(); showTour() }}>
          How it works
        </button>
        <Link to="/#faq" onClick={closeMenu}>FAQ</Link>
        <Link to="/sign-in" className="md:hidden" onClick={closeMenu}>Sign In</Link>
      </div>
    </nav>
  )
}

export default function Header({ home }) {
  return (
    <header className="site-header">
      <div className="wrap flex items-center justify-between">
        <Brand />
        {home ? (
          <>
            <Navigation />
            <div className="auth-links flex items-center">
              <Link to="/sign-in" className="hidden font-medium hover:text-blue-300 md:block">
                Sign In
              </Link>
              <Link to="/register" className="button primary">
                Get Started <ArrowRight size={17} className="hidden sm:block" />
              </Link>
            </div>
          </>
        ) : (
          <Link to="/" className="flex items-center gap-2 text-sm text-muted hover:text-white">
            <ArrowLeft size={16} /> Back home
          </Link>
        )}
      </div>
    </header>
  )
}
