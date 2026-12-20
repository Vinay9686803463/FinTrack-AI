import { Toaster } from 'react-hot-toast'
import ErrorBoundary from './components/common/ErrorBoundary'
import AppRoutes from './routes/AppRoutes'

export default function App() {
  return (
    <ErrorBoundary>
      <AppRoutes />
      <Toaster
        position="bottom-center"
        toastOptions={{ style: { background: '#111827', color: '#f8fafc' } }}
      />
    </ErrorBoundary>
  )
}
