import { useState } from 'react'
import toast from 'react-hot-toast'
import { Link, useNavigate } from 'react-router-dom'
import AuthLayout from '../../components/auth/AuthLayout'
import { authError, authService } from '../../services/authService'
import { emailToken, forgetLink } from '../../services/emailLink'

export default function VerifyEmail() {
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(emailToken() ? '' : 'Open your email link or request a new one.')
  async function confirm() {
    setBusy(true)
    try {
      await authService.verify(emailToken())
      forgetLink()
      toast.success('Email verified. You can now sign in.')
      navigate('/login', { replace: true })
    } catch (failure) {
      setError(authError(failure))
      setBusy(false)
    }
  }
  return (
    <AuthLayout title="Confirm your email" description="Confirm this address to finish creating your FinTrack AI account.">
      {error && <p className="auth-alert mb-4" role="alert">{error}</p>}
      {emailToken() && <button type="button" className="button primary w-full" disabled={busy} onClick={confirm}>
        {busy ? 'Verifying…' : 'Verify email'}
      </button>}
      <p className="auth-bottom"><Link className="text-link" to="/check-email">Request a new link</Link></p>
    </AuthLayout>
  )
}
