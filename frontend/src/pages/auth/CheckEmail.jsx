import toast from 'react-hot-toast'
import { Link, useLocation } from 'react-router-dom'
import AuthLayout from '../../components/auth/AuthLayout'
import { EmailField, Submit } from '../../components/auth/FormControls'
import { emailSchema, useAuthForm } from '../../hooks/useAuthForm'
import { authService } from '../../services/authService'

export default function CheckEmail() {
  const { state } = useLocation()
  const recovery = state?.recovery
  const { form, submit } = useAuthForm(emailSchema, async (data) => {
    const result = await (recovery ? authService.forgot(data) : authService.resend(data))
    toast.success(result.data.message)
  }, { email: state?.email || '' })
  return (
    <AuthLayout title={state?.email ? 'Check your email' : 'Verify your email'}
      description={state?.email
        ? `If eligible, you’ll receive a ${recovery ? 'reset link valid for 30 minutes' : 'verification link valid for 24 hours'}. Check your spam folder, too.`
        : 'Enter your email to request a new verification link.'}>
      <form noValidate onSubmit={submit}>
        <EmailField form={form} />
        <Submit form={form}>{recovery ? 'Resend reset link' : 'Resend verification'}</Submit>
      </form>
      <p className="auth-bottom"><Link className="text-link" to="/login">Back to sign in</Link></p>
    </AuthLayout>
  )
}
