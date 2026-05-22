import { useState, useEffect } from 'react'
import { apiFetch } from '../api'
import RetryButton from '../components/RetryButton'

const FILTERS = ['ALL', 'PENDING', 'SUCCESS', 'FAILED', 'DEAD']

const STATUS_BADGE = {
  pending: 'bg-gray-700 text-gray-300',
  success: 'bg-green-900/30 text-green-400',
  failed:  'bg-amber-900/30 text-amber-400',
  dead:    'bg-red-900/30 text-red-400',
}

export default function DeliveryAttempts() {
  const [attempts, setAttempts] = useState([])
  const [loading, setLoading]   = useState(true)
  const [error, setError]       = useState(null)
  const [filter, setFilter]     = useState('ALL')

  const load = () => {
    setLoading(true)
    const qs = filter !== 'ALL' ? `?status=${filter.toLowerCase()}` : ''
    apiFetch(`/api/dashboard/attempts${qs}`)
      .then(d => { setAttempts(d); setLoading(false) })
      .catch(e => { setError(e.message); setLoading(false) })
  }

  useEffect(() => { load() }, [filter])

  return (
    <div>
      {/* Header + filter pills */}
      <div className="flex justify-between items-center mb-4 flex-wrap gap-3">
        <h2 className="text-lg font-semibold text-white">
          Delivery Attempts <span className="text-sm font-normal text-gray-500">(latest 50)</span>
        </h2>
        <div className="flex gap-1">
          {FILTERS.map(f => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`text-xs px-3 py-1.5 rounded-full transition-colors ${
                filter === f
                  ? 'bg-purple-700 text-white'
                  : 'bg-[#1a1a3e] text-gray-400 hover:text-white border border-purple-900/30'
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="text-red-400 text-sm mb-4 bg-red-900/20 border border-red-900/30 px-4 py-2 rounded">
          {error}
        </div>
      )}

      <div className="bg-[#1a1a3e] border border-purple-900/30 rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-purple-900/30 text-gray-400 text-xs uppercase">
              <th className="text-left px-4 py-3">Event Type</th>
              <th className="text-left px-4 py-3">Client</th>
              <th className="text-left px-4 py-3">Status</th>
              <th className="text-center px-4 py-3">Tries</th>
              <th className="text-left px-4 py-3">Response</th>
              <th className="text-left px-4 py-3">Last Attempt</th>
              <th className="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody>
            {loading && (
              <tr><td colSpan={7} className="text-center text-gray-500 py-10">Loading...</td></tr>
            )}
            {!loading && attempts.length === 0 && (
              <tr>
                <td colSpan={7} className="text-center text-gray-500 py-10">
                  No {filter !== 'ALL' ? filter.toLowerCase() + ' ' : ''}attempts found.
                </td>
              </tr>
            )}
            {!loading && attempts.map(a => (
              <tr key={a.id} className="border-b border-purple-900/20 hover:bg-purple-900/10 transition-colors">
                <td className="px-4 py-3">
                  <code className="text-purple-300 text-xs">{a.event_type}</code>
                </td>
                <td className="px-4 py-3 text-gray-300">{a.client_name}</td>
                <td className="px-4 py-3">
                  <span className={`text-xs px-2 py-0.5 rounded-full ${STATUS_BADGE[a.status] || 'text-gray-400'}`}>
                    {a.status}
                  </span>
                </td>
                <td className="px-4 py-3 text-gray-400 text-center">{a.attempt_count}</td>
                <td className="px-4 py-3">
                  {a.last_response_code ? (
                    <span className={`text-xs font-mono ${a.last_response_code < 300 ? 'text-green-400' : 'text-red-400'}`}>
                      {a.last_response_code}
                    </span>
                  ) : <span className="text-gray-600">—</span>}
                </td>
                <td className="px-4 py-3 text-gray-400 text-xs whitespace-nowrap">
                  {a.last_attempted_at ? new Date(a.last_attempted_at).toLocaleString() : '—'}
                </td>
                <td className="px-4 py-3">
                  {(a.status === 'failed' || a.status === 'dead') && (
                    <RetryButton attemptId={a.id} onSuccess={load} />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
