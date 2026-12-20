import Brand from '../common/Brand'
import ConnectionStatus from '../common/ConnectionStatus'

export default function Footer() {
  return (
    <footer className="border-t border-line">
      <div className="wrap flex flex-col items-center justify-between gap-5 py-8 sm:flex-row">
        <Brand />
        <small className="text-muted">© {new Date().getFullYear()} FinTrack AI</small>
        <ConnectionStatus />
      </div>
    </footer>
  )
}
