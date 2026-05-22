import { useState, useEffect } from 'react'
import { apiFetch } from '../api'

const EMPTY_FORM = { client_name: '', target_url: '', secret: '', event_filter: '' }

const FORM_FIELDS = [
  { name: 'client_name',  label: 'Client Name',      placeholder: 'Salesforce',                      required: true  },
  { name: 'target_url',   label: 'Target URL',        placeholder: 'https://api.example.com/hook',    required: true  },
  { name: 'event_filter', label: 'Event Filter',      placeholder: 'conversion.* or *',              required: true  },
  { name: 'secret',       label: 'Secret (optional)', placeholder: 'HMAC signing key',               required: false },
]

export default function Subscriptions() {
  const [subs, setSubs]         = useState([])
  const [loading, setLoading]   = useState(true)
  const [error, setError]       = useState(null)
  const [showModal, setModal]   = useState(false)
  const [form, setForm]         = useState(EMPTY_FORM)
  const [submitting, setSub]    = useState(false)

  const load = () => {
    setLoading(true)
    apiFetch('/api/subscriptions')
      .then(d => { setSubs(d); setLoading(false) })
      .catch(e => { setError(e.message); setLoading(false) })
  }

  useEffect(() => { load() }, [])

  const handleAdd = async (e) => {
    e.preventDefault()
    setSub(true)
    setError(null)
    try {
      await apiFetch('/api/subscriptions', {
        method: 'POST',
        body: JSON.stringify({ ...form, secret: form.secret || null }),
      })
      setModal(false)
      setForm(EMPTY_FORM)
      load()
    } catch (e) {
      setError(e.message)
    }
    setSub(false)
  }

  const handleDeactivate = async (id) => {
    setError(null)
    try {
      await apiFetch(`/api/subscriptions/${id}`, { method: 'DELETE' })
      load()
    } catch (e) {
      setError(e.message)
    }
  }

  if (loading) return <Spinner />

  return (
    <div>
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-lg font-semibold text-white">Subscriptions</h2>
        <button
          onClick={() => { setModal(true); setError(null) }}
          className="bg-purple-700 hover:bg-purple-600 text-white text-sm px-4 py-2 rounded transition-colors"
        >
          + Add Subscription
        </button>
      </div>

      {error && <ErrorBanner msg={error} />}

      <div className="bg-[#1a1a3e] border border-purple-900/30 rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-purple-900/30 text-gray-400 text-xs uppercase">
              {['Client', 'Target URL', 'Event Filter', 'Status', 'Created', ''].map(h => (
                <th key={h} className="text-left px-4 py-3">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {subs.length === 0 && (
              <tr><td colSpan={6} className="text-center text-gray-500 py-10">No subscriptions yet.</td></tr>
            )}
            {subs.map(sub => (
              <tr key={sub.id} className="border-b border-purple-900/20 hover:bg-purple-900/10 transition-colors">
                <td className="px-4 py-3 font-medium text-white">{sub.client_name}</td>
                <td className="px-4 py-3 text-gray-400 max-w-xs truncate text-xs">{sub.target_url}</td>
                <td className="px-4 py-3">
                  <code className="bg-purple-900/30 text-purple-300 px-2 py-0.5 rounded text-xs">{sub.event_filter}</code>
                </td>
                <td className="px-4 py-3">
                  <StatusPill active={sub.is_active} />
                </td>
                <td className="px-4 py-3 text-gray-400 text-xs">
                  {new Date(sub.created_at).toLocaleDateString()}
                </td>
                <td className="px-4 py-3">
                  {sub.is_active && (
                    <button
                      onClick={() => handleDeactivate(sub.id)}
                      className="text-xs text-red-400 hover:text-red-300 hover:bg-red-900/20 px-2 py-1 rounded transition-colors"
                    >
                      Deactivate
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Add Subscription Modal */}
      {showModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-[#1a1a3e] border border-purple-900/40 rounded-xl p-6 w-full max-w-md">
            <h3 className="text-lg font-semibold text-white mb-5">New Subscription</h3>
            {error && <ErrorBanner msg={error} />}
            <form onSubmit={handleAdd} className="space-y-4">
              {FORM_FIELDS.map(({ name, label, placeholder, required }) => (
                <div key={name}>
                  <label className="block text-xs text-gray-400 mb-1">{label}</label>
                  <input
                    type="text"
                    value={form[name]}
                    onChange={e => setForm(f => ({ ...f, [name]: e.target.value }))}
                    placeholder={placeholder}
                    required={required}
                    className="w-full bg-[#0f0f23] border border-purple-900/40 rounded px-3 py-2 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-purple-500 transition-colors"
                  />
                </div>
              ))}
              <div className="flex gap-3 pt-2">
                <button
                  type="submit"
                  disabled={submitting}
                  className="flex-1 bg-purple-700 hover:bg-purple-600 disabled:opacity-50 text-white py-2 rounded text-sm font-medium transition-colors"
                >
                  {submitting ? 'Creating...' : 'Create'}
                </button>
                <button
                  type="button"
                  onClick={() => { setModal(false); setError(null) }}
                  className="flex-1 bg-gray-700 hover:bg-gray-600 text-white py-2 rounded text-sm transition-colors"
                >
                  Cancel
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}

function StatusPill({ active }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full ${
      active ? 'bg-green-900/30 text-green-400' : 'bg-gray-700 text-gray-400'
    }`}>
      {active ? 'Active' : 'Inactive'}
    </span>
  )
}

function Spinner() {
  return <p className="text-gray-400 text-center py-10">Loading...</p>
}

function ErrorBanner({ msg }) {
  return (
    <div className="text-red-400 text-sm mb-4 bg-red-900/20 border border-red-900/30 px-4 py-2 rounded">
      {msg}
    </div>
  )
}
