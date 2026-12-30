import { useState } from 'react'
import { useAuth } from '../../hooks/useAuth'
import { authService } from '../../services/authService'

export default function GoogleLoginButton() {
  const { google } = useAuth()
  const [pending, setPending] = useState(false)
  const [failed, setFailed] = useState(false)
  async function signIn() {
    setFailed(false)
    setPending(true)
    try {
      await authService.googleLogin()
    } catch {
      setFailed(true)
    } finally {
      setPending(false)
    }
  }
  return (
    <>
      <button type="button" className="button secondary google-button" disabled={!google || pending}
        aria-busy={pending} onClick={signIn}>
        <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true">
          <path fill="#4285F4" d="M22.6 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.94a5.08 5.08 0 0 1-2.2 3.34v2.76h3.56c2.08-1.92 3.3-4.74 3.3-8.11Z" />
          <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.3-2.64l-3.56-2.76c-.99.66-2.25 1.05-3.74 1.05a6.6 6.6 0 0 1-6.21-4.55H2.1v2.85A11 11 0 0 0 12 23Z" />
          <path fill="#FBBC05" d="M5.79 14.1a6.72 6.72 0 0 1 0-4.2V7.05H2.1a11.06 11.06 0 0 0 0 9.9Z" />
          <path fill="#EA4335" d="M12 5.35c1.62 0 3.07.56 4.21 1.65l3.15-3.15A10.57 10.57 0 0 0 12 1a11 11 0 0 0-9.9 6.05L5.79 9.9A6.6 6.6 0 0 1 12 5.35Z" />
        </svg>
        {google ? 'Continue with Google' : 'Google sign-in unavailable'}
      </button>
      {failed && <p role="alert" className="auth-alert">Couldn’t start Google sign-in. Please try again.</p>}
      <div className="auth-divider">or use email</div>
    </>
  )
}
