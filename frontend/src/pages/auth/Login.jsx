import { Link } from 'react-router-dom'
import { z } from 'zod'
import AuthLayout from '../../components/auth/AuthLayout'
import { EmailField, Submit } from '../../components/auth/FormControls'
import PasswordInput from '../../components/auth/PasswordInput'
import { useAuth } from '../../hooks/useAuth'
import { emailSchema, useAuthForm } from '../../hooks/useAuthForm'
import { authService } from '../../services/authService'

const schema = emailSchema.extend({
  password: z.string().min(1, 'Enter your password.'),
  remember_me: z.boolean(),
})

export default function Login() {
  const { expired } = useAuth()
  const { form, submit } = useAuthForm(schema, authService.login, { remember_me: false })
  return (
    <AuthLayout title="Welcome back" description="Sign in to your FinTrack AI account." account>
      {expired && <p role="status" className="auth-alert mb-4">Your session ended. Please sign in again.</p>}
      <form noValidate onSubmit={submit}>
        <EmailField form={form} />
        <PasswordInput field={form.register('password')} error={form.formState.errors.password}
          placeholder="Enter your password" autoComplete="current-password" />
        <div className="auth-options">
          <label><input type="checkbox" {...form.register('remember_me')} />Remember me in this tab</label>
          <Link to="/forgot-password" className="text-link">Forgot password?</Link>
        </div>
        <Submit form={form}>Sign In</Submit>
      </form>
      <p className="auth-bottom">New to FinTrack AI? <Link className="text-link" to="/register">Create an account</Link></p>
      <p className="auth-resend"><Link to="/check-email">Resend verification email</Link></p>
    </AuthLayout>
  )
}
