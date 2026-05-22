// Base URL injected by docker-compose via VITE_API_URL env var.
// Falls back to localhost:8000 for local dev without Docker.
const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'

export async function apiFetch(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const msg = await res.text().catch(() => res.statusText)
    throw new Error(`${res.status}: ${msg}`)
  }
  if (res.status === 204) return null
  return res.json()
}
