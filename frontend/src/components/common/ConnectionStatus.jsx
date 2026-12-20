import { LoaderCircle, RefreshCw } from 'lucide-react'
import toast from 'react-hot-toast'
import { useHealth } from '../../hooks/useHealth'

export default function ConnectionStatus() {
  const { isPending, isFetching, isError, refetch } = useHealth()
  const checking = isPending || (isError && isFetching)

  async function retry() {
    const result = await refetch()
    if (result.isSuccess) toast.success('Backend connected')
    else toast.error('Backend unavailable. Check your connection or try again later.')
  }

  return (
    <div className="flex items-center gap-3 text-sm text-muted">
      <span role="status" className="flex items-center gap-2">
        {checking ? (
          <><LoaderCircle className="motion-safe:animate-spin" size={16} /> Checking connection</>
        ) : (
          <>
            <span className={`size-2 rounded-full ${isError ? 'bg-warning' : 'bg-income'}`} />
            {isError ? 'Backend unavailable' : 'Backend connected'}
          </>
        )}
      </span>
      {isError && !checking && (
        <button type="button" onClick={retry} className="text-link flex min-h-10 items-center gap-1">
          <RefreshCw size={14} /> Retry
        </button>
      )}
    </div>
  )
}
