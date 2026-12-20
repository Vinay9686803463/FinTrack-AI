import { useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { Eye, EyeOff, Info, LockKeyhole, Mail, UserRound } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router-dom'
import { z } from 'zod'

const signIn = z.object({
  email: z.email('Enter a valid email address.'),
  password: z.string().min(1, 'Enter a password.'),
})
const registration = signIn.extend({ name: z.string().trim().min(1, 'Enter a name.') })

function Field({ icon: Icon, label, field, error, children, ...props }) {
  return (
    <div>
      <label htmlFor={field.name}>{label}</label>
      <div className="field">
        <Icon size={18} />
        <input
          id={field.name}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${field.name}-error` : undefined}
          required
          {...field}
          {...props}
        />
        {children}
      </div>
      {error && <p role="alert" id={`${field.name}-error`} className="mt-2 text-sm text-red-300">{error.message}</p>}
    </div>
  )
}

export default function AuthPage({ registering = false }) {
  const [visible, setVisible] = useState(false)
  const { register, formState: { errors } } = useForm({
    resolver: zodResolver(registering ? registration : signIn),
    mode: 'onTouched',
  })
  const title = registering ? 'Create your account' : 'Sign In'

  return (
    <section className="auth-page">
      <div className="auth-panel">
        <h1>{title}</h1>
        <p className="preview-notice" id="preview-notice">
          <Info size={18} />
          Preview only. Sign-in and registration aren’t available yet.
        </p>
        <form
          noValidate
          autoComplete="off"
          aria-describedby="preview-notice"
          onSubmit={(event) => event.preventDefault()}
          className="grid gap-5"
        >
          {registering && (
            <Field icon={UserRound} field={register('name')} error={errors.name} label="Full name" placeholder="Your name" />
          )}
          <Field icon={Mail} field={register('email')} error={errors.email} label="Email address" type="email" placeholder="you@example.com" />
          <Field
            icon={LockKeyhole}
            field={register('password')}
            error={errors.password}
            label="Password"
            type={visible ? 'text' : 'password'}
            placeholder={registering ? 'Create a password' : 'Enter your password'}
            autoComplete="off"
          >
            <button
              type="button"
              className="icon-button"
              onClick={() => setVisible(!visible)}
              aria-label={visible ? 'Hide password' : 'Show password'}
            >
              {visible ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </Field>
          <button type="submit" disabled className="button primary mt-1">
            {registering ? 'Register' : 'Sign In'}
          </button>
        </form>
        <p className="mt-6 text-center text-sm text-muted">
          {registering ? 'Already have an account? ' : 'New to FinTrack AI? '}
          <Link to={registering ? '/sign-in' : '/register'} className="text-link">
            {registering ? 'Sign In' : 'Register'}
          </Link>
        </p>
      </div>
    </section>
  )
}
