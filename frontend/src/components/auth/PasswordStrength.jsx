import { useWatch } from 'react-hook-form'

export default function PasswordStrength({ control }) {
  const value = useWatch({ control, name: 'password', defaultValue: '' })
  const length = Array.from(value).length
  const predictable = new Set(value.toLowerCase()).size < 6 || /^(password|qwerty|123456|letmein)/i.test(value)
  const score = !length ? 0 : length < 15 || predictable ? 1 : length < 20 ? 2 : 3
  const labels = ['Use 15–256 characters. Spaces are welcome.', length < 15 ? 'Too short · At least 15 characters' : 'Weak · Use a less common phrase', 'Good length', 'Strong length']
  return (
    <div id="strength" className="strength" data-score={score}>
      <div className="flex gap-1.5" aria-hidden="true">
        {[1, 2, 3].map((n) => <span key={n} className={n <= score ? 'filled' : ''} />)}
      </div>
      <p aria-live="polite">{labels[score]}</p>
    </div>
  )
}
