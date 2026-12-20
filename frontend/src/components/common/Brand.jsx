import { Link } from 'react-router-dom'

export default function Brand() {
  return (
    <Link to="/" aria-label="FinTrack AI home" className="inline-flex items-center gap-2.5">
      <img src="/fintrack.svg" width="36" height="36" alt="" />
      <span className="brand-name">FinTrack <span>AI</span></span>
    </Link>
  )
}
