import { Toaster } from 'react-hot-toast'
import ErrorBoundary from './components/common/ErrorBoundary'
import AppRoutes from './routes/AppRoutes'

export default function App() {
  return (
    <ErrorBoundary>
      <AppRoutes />
      <Toaster
        position="bottom-center"
        toastOptions={{
          removeDelay: 0,
          // Keep live text at full contrast until removal, including in light mode.
          style: { background: '#111827', color: '#f8fafc', animation: 'none' },
        }}
      />
    </ErrorBoundary>
  )
}
