import { useState } from 'react'
import { apiFetch } from '../api'

export default function RetryButton({ attemptId, onSuccess }) {
  const [state, setState] = useState('idle')   // idle | loading | done | error

  const handleRetry = async () => {
    setState('loading')
    try {
      await apiFetch(`/api/dashboard/attempts/${attemptId}/retry`, { method: 'POST' })
      setState('done')
      setTimeout(() => { setState('idle'); onSuccess() }, 1500)
    } catch {
      setState('error')
      setTimeout(() => setState('idle'), 2000)
    }
  }

  if (state === 'done')  return <span className="text-xs text-green-400 font-medium">Queued ✓</span>
  if (state === 'error') return <span className="text-xs text-red-400 font-medium">Failed ✗</span>

  return (
    <button
      onClick={handleRetry}
      disabled={state === 'loading'}
      className="text-xs bg-purple-900/40 hover:bg-purple-700 disabled:opacity-50 text-purple-300 hover:text-white px-3 py-1 rounded transition-colors border border-purple-900/40"
    >
      {state === 'loading' ? '...' : 'Retry'}
    </button>
  )
}
