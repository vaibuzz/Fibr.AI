import { useState, useEffect, useCallback } from 'react'
import { apiFetch } from './api'
import Subscriptions from './pages/Subscriptions'
import Events from './pages/Events'
import DeliveryAttempts from './pages/DeliveryAttempts'

const TABS = ['Subscriptions', 'Events', 'Delivery Attempts']

const EXAMPLE_EVENTS = [
  { event_type: 'order.created',   payload: { order_id: 1001, amount: 149.99, currency: 'USD' } },
  { event_type: 'conversion.completed', payload: { visitor_id: 'v_demo', value: 2500, page_url: 'fibr.ai/pricing' } },
  { event_type: 'page.personalized',   payload: { variant: 'hero-v2', visitor_id: 'v_demo', country: 'IN' } },
  { event_type: 'experiment.started',  payload: { experiment_id: 'exp_99', variants: ['control', 'v1'] } },
]

function StatCard({ label, value, color }) {
  return (
    <div className="bg-[#1a1a3e] border border-purple-900/30 rounded-lg px-4 py-3 min-w-[130px]">
      <p className="text-xs text-gray-400 uppercase tracking-wide">{label}</p>
      <p className={`text-2xl font-bold mt-1 ${color}`}>{value ?? '—'}</p>
    </div>
  )
}

function IngestModal({ onClose, onSuccess }) {
  const [eventType, setEventType] = useState('order.created')
  const [payload, setPayload]     = useState(JSON.stringify({ order_id: 1001, amount: 149.99, currency: 'USD' }, null, 2))
  const [idempKey, setIdempKey]   = useState('')
  const [loading, setLoading]     = useState(false)
  const [result, setResult]       = useState(null)
  const [error, setError]         = useState(null)

  const loadExample = (ex) => {
    setEventType(ex.event_type)
    setPayload(JSON.stringify(ex.payload, null, 2))
    setResult(null)
    setError(null)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setResult(null)
    setError(null)
    try {
      const parsed = JSON.parse(payload)
      const body = { event_type: eventType, payload: parsed }
      if (idempKey.trim()) body.idempotency_key = idempKey.trim()
      const r = await apiFetch('/api/ingest', { method: 'POST', body: JSON.stringify(body) })
      setResult(r)
      onSuccess()
    } catch (err) {
      setError(err.message.includes('JSON') ? 'Payload is not valid JSON' : err.message)
    }
    setLoading(false)
  }

  return (
    <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
      <div className="bg-[#1a1a3e] border border-purple-900/40 rounded-xl p-6 w-full max-w-lg">
        <div className="flex justify-between items-center mb-5">
          <h3 className="text-lg font-semibold text-white">Send Event</h3>
          <button onClick={onClose} className="text-gray-500 hover:text-white text-xl leading-none">&times;</button>
        </div>

        {/* Quick-fill examples */}
        <div className="flex flex-wrap gap-1.5 mb-5">
          <span className="text-xs text-gray-500 self-center mr-1">Examples:</span>
          {EXAMPLE_EVENTS.map(ex => (
            <button
              key={ex.event_type}
              onClick={() => loadExample(ex)}
              className="text-xs px-2.5 py-1 rounded-full bg-purple-900/40 text-purple-300 hover:bg-purple-700 hover:text-white transition-colors border border-purple-900/40"
            >
              {ex.event_type}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs text-gray-400 mb-1">Event Type <span className="text-red-400">*</span></label>
            <input
              value={eventType}
              onChange={e => setEventType(e.target.value)}
              required
              placeholder="order.created"
              className="w-full bg-[#0f0f23] border border-purple-900/40 rounded px-3 py-2 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-purple-500 font-mono"
            />
          </div>

          <div>
            <label className="block text-xs text-gray-400 mb-1">Payload (JSON) <span className="text-red-400">*</span></label>
            <textarea
              value={payload}
              onChange={e => setPayload(e.target.value)}
              rows={6}
              required
              className="w-full bg-[#0f0f23] border border-purple-900/40 rounded px-3 py-2 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-purple-500 font-mono resize-y"
            />
          </div>

          <div>
            <label className="block text-xs text-gray-400 mb-1">Idempotency Key <span className="text-gray-600">(optional)</span></label>
            <input
              value={idempKey}
              onChange={e => setIdempKey(e.target.value)}
              placeholder="Leave blank to auto-generate"
              className="w-full bg-[#0f0f23] border border-purple-900/40 rounded px-3 py-2 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-purple-500 font-mono"
            />
          </div>

          {error && (
            <div className="text-red-400 text-sm bg-red-900/20 border border-red-900/30 px-3 py-2 rounded">
              {error}
            </div>
          )}

          {result && (
            <div className={`text-sm px-3 py-2 rounded border ${
              result.status === 'queued'
                ? 'bg-green-900/20 border-green-900/30 text-green-400'
                : 'bg-amber-900/20 border-amber-900/30 text-amber-400'
            }`}>
              {result.status === 'queued'
                ? `Queued — matched ${result.matched_subscriptions} subscription${result.matched_subscriptions !== 1 ? 's' : ''}`
                : 'Duplicate — this event was already ingested'}
              <span className="block text-xs text-gray-500 mt-0.5">event_id: {result.event_id}</span>
            </div>
          )}

          <div className="flex gap-3 pt-1">
            <button
              type="submit"
              disabled={loading}
              className="flex-1 bg-purple-700 hover:bg-purple-600 disabled:opacity-50 text-white py-2 rounded text-sm font-medium transition-colors"
            >
              {loading ? 'Sending…' : 'Send Event'}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="flex-1 bg-gray-700 hover:bg-gray-600 text-white py-2 rounded text-sm transition-colors"
            >
              Close
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export default function App() {
  const [activeTab, setActiveTab]     = useState('Subscriptions')
  const [stats, setStats]             = useState(null)
  const [apiDown, setApiDown]         = useState(false)
  const [showIngest, setShowIngest]   = useState(false)
  const [eventsKey, setEventsKey]     = useState(0)   // bump to force Events refresh

  const fetchStats = useCallback(() => {
    apiFetch('/api/dashboard/stats')
      .then(d => { setStats(d); setApiDown(false) })
      .catch(() => setApiDown(true))
  }, [])

  // Poll stats every 10 seconds
  useEffect(() => {
    fetchStats()
    const id = setInterval(fetchStats, 10000)
    return () => clearInterval(id)
  }, [fetchStats])

  const handleIngestSuccess = () => {
    fetchStats()
    setEventsKey(k => k + 1)   // refresh Events tab
    setActiveTab('Events')      // switch to Events tab so user sees the new event
  }

  return (
    <div className="min-h-screen bg-[#0f0f23] text-gray-100 font-sans">

      {showIngest && (
        <IngestModal
          onClose={() => setShowIngest(false)}
          onSuccess={handleIngestSuccess}
        />
      )}

      {/* Sticky header with stats bar + tab bar */}
      <header className="sticky top-0 z-10 border-b border-purple-900/40 bg-[#0f0f23]/95 backdrop-blur">
        <div className="max-w-7xl mx-auto px-6 pt-4 pb-0">

          {/* Title row */}
          <div className="flex items-center gap-3 mb-4">
            <div className="w-8 h-8 rounded-full bg-purple-700 flex items-center justify-center font-bold text-sm">f</div>
            <h1 className="text-xl font-bold text-white">fibr.ai Webhook Dashboard</h1>
            <div className="ml-auto flex items-center gap-3">
              {apiDown && (
                <span className="text-xs text-amber-400 bg-amber-900/30 px-3 py-1 rounded-full">
                  API unreachable — check docker-compose
                </span>
              )}
              <button
                onClick={() => setShowIngest(true)}
                className="bg-purple-700 hover:bg-purple-600 text-white text-sm px-4 py-1.5 rounded-lg transition-colors font-medium"
              >
                + Send Event
              </button>
            </div>
          </div>

          {/* Stats bar */}
          <div className="flex gap-3 flex-wrap mb-4">
            <StatCard label="Subscriptions"     value={stats?.total_subscriptions}   color="text-purple-400" />
            <StatCard label="Events Today"      value={stats?.total_events_today}    color="text-blue-400" />
            <StatCard label="Success"           value={stats?.successful_deliveries} color="text-green-400" />
            <StatCard label="Failed"            value={stats?.failed_deliveries}     color="text-amber-400" />
            <StatCard label="Dead"              value={stats?.dead_deliveries}       color="text-red-400" />
          </div>

          {/* Tab bar */}
          <nav className="flex gap-1">
            {TABS.map(tab => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                className={`px-4 py-2 rounded-t text-sm font-medium transition-colors ${
                  activeTab === tab
                    ? 'bg-purple-700 text-white'
                    : 'text-gray-400 hover:text-white hover:bg-[#1a1a3e]'
                }`}
              >
                {tab}
              </button>
            ))}
          </nav>
        </div>
      </header>

      {/* Tab content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {activeTab === 'Subscriptions'     && <Subscriptions />}
        {activeTab === 'Events'            && <Events key={eventsKey} />}
        {activeTab === 'Delivery Attempts' && <DeliveryAttempts />}
      </main>
    </div>
  )
}
