import { useState, useEffect } from 'react'
import { apiFetch } from '../api'

const STATUS_BADGE = {
  pending: 'bg-gray-700 text-gray-300',
  success: 'bg-green-900/30 text-green-400',
  failed:  'bg-amber-900/30 text-amber-400',
  dead:    'bg-red-900/30 text-red-400',
}

export default function Events() {
  const [events, setEvents]     = useState([])
  const [loading, setLoading]   = useState(true)
  const [error, setError]       = useState(null)
  const [expanded, setExpanded] = useState(null)
  const [attempts, setAttempts] = useState({})   // { eventId: [] }

  useEffect(() => {
    apiFetch('/api/dashboard/events')
      .then(d => { setEvents(d); setLoading(false) })
      .catch(e => { setError(e.message); setLoading(false) })
  }, [])

  const toggleRow = async (id) => {
    if (expanded === id) { setExpanded(null); return }
    setExpanded(id)
    if (!attempts[id]) {
      apiFetch(`/api/dashboard/events/${id}/attempts`)
        .then(d => setAttempts(a => ({ ...a, [id]: d })))
        .catch(() => setAttempts(a => ({ ...a, [id]: [] })))
    }
  }

  if (loading) return <p className="text-gray-400 text-center py-10">Loading events...</p>
  if (error)   return <p className="text-red-400 text-center py-10">Error: {error}</p>

  return (
    <div>
      <h2 className="text-lg font-semibold text-white mb-4">
        Events <span className="text-sm font-normal text-gray-500">(latest 50)</span>
      </h2>
      <div className="bg-[#1a1a3e] border border-purple-900/30 rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-purple-900/30 text-gray-400 text-xs uppercase">
              <th className="text-left px-4 py-3">Event Type</th>
              <th className="text-left px-4 py-3">Payload Preview</th>
              <th className="text-left px-4 py-3">Received</th>
            </tr>
          </thead>
          <tbody>
            {events.length === 0 && (
              <tr>
                <td colSpan={3} className="text-center text-gray-500 py-10">
                  No events yet. POST to /api/ingest to create one.
                </td>
              </tr>
            )}
            {events.flatMap(ev => {
              const rows = [
                <tr
                  key={ev.id}
                  onClick={() => toggleRow(ev.id)}
                  className={`border-b border-purple-900/20 cursor-pointer transition-colors ${
                    expanded === ev.id ? 'bg-purple-900/20' : 'hover:bg-purple-900/10'
                  }`}
                >
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <span className={`text-xs transition-transform duration-150 inline-block ${expanded === ev.id ? 'rotate-90' : ''}`}>▶</span>
                      <code className="text-purple-300">{ev.event_type}</code>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-gray-400 font-mono text-xs max-w-xs truncate">
                    {JSON.stringify(ev.payload).slice(0, 80)}
                  </td>
                  <td className="px-4 py-3 text-gray-400 text-xs whitespace-nowrap">
                    {new Date(ev.received_at).toLocaleString()}
                  </td>
                </tr>,
              ]

              if (expanded === ev.id) {
                rows.push(
                  <tr key={`${ev.id}-exp`} className="bg-[#0f0f23]">
                    <td colSpan={3} className="px-6 py-4">
                      <p className="text-xs text-gray-500 uppercase tracking-wide mb-3">Delivery Attempts</p>
                      {!attempts[ev.id] ? (
                        <p className="text-gray-500 text-sm">Loading...</p>
                      ) : attempts[ev.id].length === 0 ? (
                        <p className="text-gray-500 text-sm">No attempts for this event.</p>
                      ) : (
                        <div className="space-y-1.5">
                          {attempts[ev.id].map(a => (
                            <div key={a.id} className="flex items-center gap-4 bg-[#1a1a3e] border border-purple-900/20 rounded px-4 py-2 text-sm">
                              <span className="text-gray-300 w-36 truncate font-medium">{a.client_name}</span>
                              <span className={`text-xs px-2 py-0.5 rounded-full ${STATUS_BADGE[a.status] || 'text-gray-400'}`}>
                                {a.status}
                              </span>
                              <span className="text-gray-500 text-xs">× {a.attempt_count}</span>
                              {a.last_response_code && (
                                <span className={`text-xs ${a.last_response_code < 300 ? 'text-green-400' : 'text-red-400'}`}>
                                  HTTP {a.last_response_code}
                                </span>
                              )}
                              {a.next_retry_at && (
                                <span className="text-xs text-amber-400 ml-auto">
                                  retry at {new Date(a.next_retry_at).toLocaleTimeString()}
                                </span>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </td>
                  </tr>
                )
              }

              return rows
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
