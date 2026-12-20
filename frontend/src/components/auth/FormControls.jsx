import { ArrowRight, LoaderCircle } from 'lucide-react'
import Field from './Field'
import PasswordInput from './PasswordInput'
import PasswordStrength from './PasswordStrength'

export function EmailField({ form }) {
  return <Field type="email" autoComplete="email" inputMode="email" autoCapitalize="none"
    field={form.register('email')} error={form.formState.errors.email} placeholder="you@example.com" />
}

export function NewPasswordFields({ form }) {
  const { register, control, formState: { errors } } = form
  return (
    <>
      <div>
        <PasswordInput field={register('password')} error={errors.password} placeholder="Create a passphrase" hint="strength" />
        <PasswordStrength control={control} />
      </div>
      <PasswordInput label="Confirm password" field={register('confirm_password')} error={errors.confirm_password}
        placeholder="Repeat your password" />
    </>
  )
}

export function Submit({ form, children }) {
  const { errors, isSubmitting } = form.formState
  return (
    <>
      {errors.root && <p className="auth-alert" role="alert">{errors.root.message}</p>}
      <button type="submit" disabled={isSubmitting} aria-busy={isSubmitting} className="button primary">
        {children}
        {isSubmitting ? <LoaderCircle className="motion-safe:animate-spin" size={18} /> : <ArrowRight size={18} />}
      </button>
    </>
  )
}
