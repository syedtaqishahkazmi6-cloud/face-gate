// src/lib/api.js — All backend API calls

const BASE = import.meta.env.VITE_API_BASE_URL || ''
const ADMIN_TOKEN = import.meta.env.VITE_ADMIN_TOKEN || localStorage.getItem('admin_token') || ''

function adminHeaders() {
  const token = localStorage.getItem('admin_token') || ADMIN_TOKEN
  return {
    'Content-Type': 'application/json',
    'x-admin-token': token,
  }
}

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: adminHeaders(),
    ...options,
  })
  if (res.status === 401) {
    localStorage.removeItem('admin_token')
    window.location.href = '/login'
    throw new Error('Unauthorized')
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || err.error || 'Request failed')
  }
  return res.json()
}

// Status
export const getStatus = () => request('/api/status')
export const getHealth = () => request('/api/health')

// Sessions
export const getSessions = () => request('/api/sessions')
export const authorizeSession = (id, pin) =>
  request(`/api/sessions/${id}/authorize`, {
    method: 'POST',
    body: JSON.stringify({ pin }),
  })
export const denySession = (id) =>
  request(`/api/sessions/${id}/deny`, { method: 'POST' })

// People
export const getPeople = () => request('/api/people')
export const deletePerson = (id) =>
  request(`/api/people/${id}`, { method: 'DELETE' })
export const updatePerson = (id, data) =>
  request(`/api/people/${id}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
export async function createPerson(formData) {
  const token = localStorage.getItem('admin_token') || ''
  const res = await fetch(`${BASE}/api/people`, {
    method: 'POST',
    headers: { 'x-admin-token': token },
    body: formData,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to create person')
  }
  return res.json()
}
export async function uploadPhoto(personId, file) {
  const token = localStorage.getItem('admin_token') || ''
  const fd = new FormData()
  fd.append('photo', file)
  const res = await fetch(`${BASE}/api/people/${personId}/photos`, {
    method: 'POST',
    headers: { 'x-admin-token': token },
    body: fd,
  })
  if (!res.ok) throw new Error('Upload failed')
  return res.json()
}

// Logs
export const getLogs = (limit = 50) => request(`/api/logs?limit=${limit}`)

// Camera
export const startCamera = () => request('/api/camera/start', { method: 'POST' })
export const stopCamera = () => request('/api/camera/stop', { method: 'POST' })
export const captureMatch = () => request('/api/camera/capture-match', { method: 'POST' })
export const reloadDB = () => request('/api/reload', { method: 'POST' })

// Relay
export const getRelayStatus = () => request('/api/relay/status')
export const setRelay = (action) => request(`/api/relay/${action}`, { method: 'POST' })

// WebSocket factory
export function createFrameSocket(onMessage) {
  const wsBase = (BASE || window.location.origin).replace(/^http/, 'ws')
  const ws = new WebSocket(`${wsBase}/ws/frames`)
  ws.onmessage = (e) => onMessage(JSON.parse(e.data))
  return ws
}
