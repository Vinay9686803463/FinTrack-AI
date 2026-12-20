import { useState } from 'react'
import toast from 'react-hot-toast'
import { Link } from 'react-router-dom'
import { z } from 'zod'
import PasswordInput from '../../components/auth/PasswordInput'
import { Submit } from '../../components/auth/FormControls'
import { useAuth } from '../../hooks/useAuth'
import { useAuthForm } from '../../hooks/useAuthForm'
import { authError, authService } from '../../services/authService'
import '../../styles/auth.css'

function LinkGoogle() {
  const { form, submit } = useAuthForm(z.object({ current_password: z.string().min(1, 'Enter your current password.') }), authService.linkGoogle)
  return (
    <details className="mt-6">
      <summary className="text-link">Link Google to a password account</summary>
      <form className="mt-4" onSubmit={submit} noValidate>
        <PasswordInput label="Current password" autoComplete="current-password"
          field={form.register('current_password')} error={form.formState.errors.current_password} />
        <Submit form={form}>Confirm and link Google</Submit>
      </form>
    </details>
  )
}

export default function AccountHome({ admin = false }) {
  const { user, google } = useAuth()
  const [busy, setBusy] = useState(false)
  async function signOut() {
    setBusy(true)
    try {
      await authService.logout()
      toast.success('Signed out.')
    } catch (error) {
      toast.error(authError(error))
      setBusy(false)
    }
  }
  return (
    <div className="auth-page">
      <section className="auth-panel wrap-anywhere">
        <h1>{admin ? 'Administrator access' : `Welcome, ${user.full_name}`}</h1>
        <p className="auth-description">Signed in as {user.email}</p>
        {user.role === 'ADMIN' && <Link to={admin ? '/dashboard' : '/admin'} className="text-link block mb-4">
          {admin ? 'My account' : 'Check administrator access'}
        </Link>}
        <button type="button" className="button primary w-full" disabled={busy} onClick={signOut}>
          {busy ? 'Signing out…' : 'Sign out'}
        </button>
        {google && !admin && <LinkGoogle />}
      </section>
    </div>
  )
}
