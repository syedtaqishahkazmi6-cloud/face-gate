// src/pages/Authorize.jsx
// Mobile-friendly page — no admin token required
// Person opens this URL on their phone to authorize gate access
import { useState, useEffect } from 'react'
import { getSessions, authorizeSession, denySession } from '../lib/api'

function SessionCard({ session, onAuthorized }) {
  const [pin, setPin] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)

  const handleAuth = async () => {
    setLoading(true)
    setError('')
    try {
      await authorizeSession(session.session_id, pin || undefined)
      setDone(true)
      onAuthorized()
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleDeny = async () => {
    setLoading(true)
    try {
      await denySession(session.session_id)
      setDone(true)
      onAuthorized()
    } finally {
      setLoading(false)
    }
  }

  if (done) {
    return (
      <div className="auth-card auth-done">
        <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#22c55e" strokeWidth="2">
          <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
        </svg>
        <p>Access processed</p>
      </div>
    )
  }

  return (
    <div className="auth-card">
      {session.profile_photo_url ? (
        <img src={session.profile_photo_url} className="auth-photo" alt={session.name} />
      ) : (
        <div className="auth-avatar">{(session.name || '?')[0].toUpperCase()}</div>
      )}
      <h2 className="auth-name">{session.name}</h2>
      <p className="auth-confidence">Match confidence: {(session.confidence * 100).toFixed(1)}%</p>

      <div className="auth-pin-row">
        <input
          type="tel"
          inputMode="numeric"
          maxLength={8}
          placeholder="Enter PIN"
          value={pin}
          onChange={e => setPin(e.target.value.replace(/\D/g, ''))}
          className="auth-pin-input"
        />
      </div>
      {error && <p className="auth-error">{error}</p>}

      <div className="auth-buttons">
        <button className="btn-authorize" onClick={handleAuth} disabled={loading}>
          {loading ? 'Authorizing…' : '✓ Authorize access'}
        </button>
        <button className="btn-deny" onClick={handleDeny} disabled={loading}>
          ✕ Deny
        </button>
      </div>
    </div>
  )
}

export default function Authorize() {
  const [sessions, setSessions] = useState([])
  const [loading, setLoading] = useState(true)

  const fetch_ = () => {
    getSessions()
      .then(r => setSessions(r.sessions || []))
      .catch(() => {})
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    fetch_()
    const t = setInterval(fetch_, 3000)
    return () => clearInterval(t)
  }, [])

  return (
    <div className="authorize-page">
      <div className="authorize-header">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
        </svg>
        <h1>Gate Authorization</h1>
      </div>

      {loading ? (
        <div className="authorize-empty">
          <div className="spinner" />
        </div>
      ) : sessions.length === 0 ? (
        <div className="authorize-empty">
          <svg width="64" height="64" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1" opacity="0.3">
            <circle cx="12" cy="12" r="10"/><path d="M12 8v4m0 4h.01"/>
          </svg>
          <p>No pending authorizations</p>
          <span>Waiting for face detection…</span>
        </div>
      ) : (
        <div className="sessions-list">
          {sessions.map(s => (
            <SessionCard key={s.session_id} session={s} onAuthorized={fetch_} />
          ))}
        </div>
      )}
    </div>
  )
}
