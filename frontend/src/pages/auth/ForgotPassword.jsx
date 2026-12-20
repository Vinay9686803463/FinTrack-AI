import { Link, useNavigate } from 'react-router-dom'
import AuthLayout from '../../components/auth/AuthLayout'
import { EmailField, Submit } from '../../components/auth/FormControls'
import { emailSchema, useAuthForm } from '../../hooks/useAuthForm'
import { authService } from '../../services/authService'

export default function ForgotPassword() {
  const navigate = useNavigate()
  const { form, submit } = useAuthForm(emailSchema, async (data) => {
    await authService.forgot(data)
    navigate('/check-email', { replace: true, state: { recovery: true, email: data.email } })
  })
  return (
    <AuthLayout title="Forgot your password?" description="Enter your account email to request a reset link.">
      <form noValidate onSubmit={submit}>
        <EmailField form={form} />
        <Submit form={form}>Send reset link</Submit>
      </form>
      <p className="auth-bottom"><Link className="text-link" to="/login">Back to sign in</Link></p>
    </AuthLayout>
  )
}
