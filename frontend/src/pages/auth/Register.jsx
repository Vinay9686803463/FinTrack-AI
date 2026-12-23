import { UserRound } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { z } from 'zod'
import AuthLayout from '../../components/auth/AuthLayout'
import Field from '../../components/auth/Field'
import { EmailField, NewPasswordFields, Submit } from '../../components/auth/FormControls'
import { emailSchema, passwordSchema, useAuthForm } from '../../hooks/useAuthForm'
import { authService } from '../../services/authService'

const schema = passwordSchema.safeExtend({
  ...emailSchema.shape,
  full_name: z.string().trim().min(1, 'Enter your full name.').max(150).regex(/\p{L}/u, 'Enter a valid name.'),
})

export default function Register() {
  const navigate = useNavigate()
  const { form, submit } = useAuthForm(schema, async (data) => {
    const result = await authService.register(data)
    if (result?.message) {
      form.setError('root', { message: result.message })
    }
    navigate('/check-email', { replace: true, state: { email: data.email } })
  })
  return (
    <AuthLayout title="Create your account" account>
      <form noValidate onSubmit={submit}>
        <Field icon={UserRound} label="Full name" field={form.register('full_name')} error={form.formState.errors.full_name}
          autoComplete="name" placeholder="Your full name" />
        <EmailField form={form} />
        <NewPasswordFields form={form} />
        <Submit form={form}>Create account</Submit>
      </form>
      {form.errors.root && <p role="alert">{form.errors.root.message}</p>}
      <p className="auth-bottom">Already have an account? <Link to="/login" className="text-link">Sign In</Link></p>
    </AuthLayout>
  )
}
