let token

export function captureEmailLink() {
  const { pathname, hash } = window.location
  if (['/reset-password', '/verify-email'].includes(pathname) && hash) {
    token = new URLSearchParams(hash.slice(1)).get('token')
    window.history.replaceState(null, '', pathname)
  }
}

export function emailToken() { return token }
export function forgetLink() { token = null }
