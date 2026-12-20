import { Eye, EyeOff, LockKeyhole } from 'lucide-react'
import { useState } from 'react'
import Field from './Field'

export default function PasswordInput({ label = 'Password', autoComplete = 'new-password', ...props }) {
  const [visible, setVisible] = useState(false)
  return (
    <Field icon={LockKeyhole} label={label} type={visible ? 'text' : 'password'}
      autoComplete={autoComplete} spellCheck={false} {...props}>
      <button type="button" className="icon-button" onClick={() => setVisible(!visible)}
        aria-label={`${visible ? 'Hide' : 'Show'} ${label.toLowerCase()}`} aria-pressed={visible}>
        {visible ? <EyeOff size={18} /> : <Eye size={18} />}
      </button>
    </Field>
  )
}
