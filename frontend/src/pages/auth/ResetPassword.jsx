import toast from 'react-hot-toast'
import { Link, useNavigate } from 'react-router-dom'
import AuthLayout from '../../components/auth/AuthLayout'
import { NewPasswordFields, Submit } from '../../components/auth/FormControls'
import { passwordSchema, useAuthForm } from '../../hooks/useAuthForm'
import { authService } from '../../services/authService'
import { emailToken, forgetLink } from '../../services/emailLink'

export default function ResetPassword() {
  const navigate = useNavigate()
  const { form, submit } = useAuthForm(passwordSchema, async (data) => {
    await authService.reset({ ...data, token: emailToken() })
    forgetLink()
    toast.success('Password changed. Sign in with your new password.')
    navigate('/login', { replace: true })
  })
  return (
    <AuthLayout title="Reset your password" description="Changing your password signs you out on all devices.">
      {emailToken() ? <form noValidate onSubmit={submit}>
        <NewPasswordFields form={form} />
        <Submit form={form}>Reset password</Submit>
      </form> : <p role="alert" className="auth-alert">Open your reset link or request a new one.</p>}
      <p className="auth-bottom"><Link className="text-link" to="/forgot-password">Request a new link</Link></p>
    </AuthLayout>
  )
}
