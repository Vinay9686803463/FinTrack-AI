import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { clearSession, queryClient, useAuthStore } from './store/authStore'
import { captureEmailLink } from './services/emailLink'
import { handoffTab } from './services/tabSession'
import '@fontsource-variable/dm-sans'
import './styles/index.css'

captureEmailLink()

window.addEventListener('pagehide', (event) => {
  handoffTab(useAuthStore.getState().tabKey)
  // A frozen page may miss logout broadcasts. Keep its old UI out of view.
  if (event.persisted) document.getElementById('root').hidden = true
})
window.addEventListener('pageshow', (event) => {
  if (!event.persisted) return
  clearSession()
  window.location.reload()
})

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </BrowserRouter>
  </StrictMode>,
)
