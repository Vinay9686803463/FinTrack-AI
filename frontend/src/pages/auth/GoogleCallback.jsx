import { Link, Navigate, useSearchParams } from 'react-router-dom'
import AuthLayout from '../../components/auth/AuthLayout'
import { useAuth } from '../../hooks/useAuth'

export default function GoogleCallback() {
  const { user, ready } = useAuth()
  const [params] = useSearchParams()
  const error = params.get('error')
  const reason = params.get('reason')

  if (!ready) return <p role="status" className="m-auto">Completing Google sign-in…</p>
  if (user && !error) return <Navigate to="/dashboard" replace />

  // Show specific error messages based on the error reason
  let title = 'Google sign-in did not complete'
  let description = 'Try again, or sign in with your password to link an existing account.'

  if (reason === 'invalid_flow') {
    title = 'Google sign-in did not complete'
    description = 'Your Google sign-in request expired or was cancelled. Please start again or sign in with your password.'
  } else if (reason === 'invalid_token') {
    title = 'Google sign-in failed'
    description = 'There was a problem validating your Google account. Please try again or sign in with your password.'
  } else if (reason === 'denied') {
    title = 'Google account conflict'
    description = 'An account with this email already exists. Please sign in with your password or use the account linking feature.'
  } else if (reason === 'invalid_grant') {
    title = 'Google sign-in failed'
    description = 'The Google sign-in request was denied. Please try again or sign in with your password.'
  } else if (reason === 'invalid_client') {
    title = 'Google configuration error'
    description = 'There is a configuration issue with Google sign-in. Please try again later or use your password.'
  } else if (reason === 'redirect_uri_mismatch') {
    title = 'Google redirect error'
    description = 'There was a redirect mismatch with Google. Please try again or sign in with your password.'
  } else if (reason === 'invalid_request') {
    title = 'Google request error'
    description = 'There was an issue with the Google sign-in request. Please try again or use your password.'
  }

  return (
    <AuthLayout title={title} description={description}>
      <Link className="text-link" to="/login">Back to sign in</Link>
    </AuthLayout>
  )
}
