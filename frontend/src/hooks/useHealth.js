import { useQuery } from '@tanstack/react-query'
import { getHealth } from '../services/api'

export function useHealth() {
  return useQuery({
    queryKey: ['api', 'health'],
    queryFn: getHealth,
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: 1,
    networkMode: 'always',
  })
}
