import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { authError } from '../services/authService'

export const emailSchema = z.object({ email: z.string().trim().pipe(z.email('Enter a valid email address.')) })
export const passwordSchema = z.object({
  password: z.string().refine((value) => {
    const n = Array.from(value).length
    return n >= 15 && n <= 256
  }, 'Use 15 to 256 characters.'),
  confirm_password: z.string(),
}).refine((data) => data.password === data.confirm_password, {
  path: ['confirm_password'], message: 'Passwords don’t match.',
})

export function useAuthForm(schema, action, defaultValues) {
  const form = useForm({ resolver: zodResolver(schema), mode: 'onTouched', defaultValues })
  const submit = form.handleSubmit(async (data) => {
    try {
      await action(data)
    } catch (error) {
      form.setError('root', { message: authError(error) })
    }
  })
  return { form, submit }
}
