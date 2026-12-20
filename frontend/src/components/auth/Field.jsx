import { Mail } from 'lucide-react'

export default function Field({ icon: Icon = Mail, label = 'Email address', field, error, children, hint, ...props }) {
  return (
    <div className="min-w-0">
      <label htmlFor={field.name}>{label}</label>
      <div className="field">
        <Icon size={18} aria-hidden="true" />
        <input
          id={field.name}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${field.name}-error` : hint}
          required
          {...field}
          {...props}
        />
        {children}
      </div>
      {error && <p role="alert" id={`${field.name}-error`} className="field-error">{error.message}</p>}
    </div>
  )
}
