// src/pages/Dashboard.jsx
import { useState, useEffect, useRef } from 'react'
import { getStatus, startCamera, stopCamera, reloadDB, getSessions, authorizeSession, denySession, setRelay, captureMatch } from '../lib/api'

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

export default function Dashboard() {
  const [status, setStatus] = useState(null)
  const [sessions, setSessions] = useState([])
  const [loading, setLoading] = useState(false)
  const [msg, setMsg] = useState('')
  const [captureResult, setCaptureResult] = useState(null)
  const imgRef = useRef(null)
  const [streamError, setStreamError] = useState(false)

  const refreshStatus = () => getStatus().then(setStatus).catch(() => {})
  const refreshSessions = () => getSessions().then(r => setSessions(r.sessions || [])).catch(() => {})

  useEffect(() => {
    refreshStatus()
    refreshSessions()
    const t1 = setInterval(refreshStatus, 4000)
    const t2 = setInterval(refreshSessions, 3000)
    return () => { clearInterval(t1); clearInterval(t2); }
  }, [])

  const flash = (text) => { setMsg(text); setTimeout(() => setMsg(''), 3000) }

  const handleCamera = async () => {
    setLoading(true)
    try {
      if (status?.camera_running) { await stopCamera(); flash('Camera stopped') }
      else { await startCamera(); flash('Camera started') }
      refreshStatus()
    } finally { setLoading(false) }
  }

  const handleReload = async () => {
    setLoading(true)
    try { await reloadDB(); flash('Recognition database reloaded') }
    finally { setLoading(false) }
  }

  const handleCaptureMatch = async () => {
    setLoading(true)
    setCaptureResult(null)
    try {
      const result = await captureMatch()
      setCaptureResult(result)
      if (result.matched) {
        flash('Face matched. Authorization is ready.')
        refreshSessions()
      } else {
        flash('No saved person matched this capture')
      }
    } catch (e) {
      flash(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleRelay = async (action) => {
    setLoading(true)
    try {
      await setRelay(action)
      flash(action === 'open' ? 'Gate open command sent' : 'Gate close command sent')
      refreshStatus()
    } catch (e) {
      flash(e.message)
    } finally {
      setLoading(false)
    }
  }

  const accuracyLabel = (backend) => {
    if (!backend) return '-'
    if (backend.includes('deepface')) return '99.65% LFW (FaceNet512)'
    if (backend.includes('sface')) return '99.60% LFW (SFace)'
    if (backend.includes('lbph')) return '~80% (LBPH fallback)'
    return backend
  }

  const relayOpen = Boolean(status?.relay_state?.relay_on)

  return (
    <div className="page">
      <div className="page-header">
        <h1>Dashboard</h1>
        <div className="actions">
          {msg && <span className="flash">{msg}</span>}
          <button
            onClick={handleCaptureMatch}
            disabled={loading || !status?.camera_running}
            className="btn-primary"
          >
            Capture and match
          </button>
          <button onClick={handleReload} disabled={loading}>Reload DB</button>
          <button
            onClick={handleCamera}
            disabled={loading}
            className={status?.camera_running ? 'btn-danger' : 'btn-primary'}
          >
            {status?.camera_running ? 'Stop camera' : 'Start camera'}
          </button>
        </div>
      </div>

      {/* Status cards */}
      <div className="stat-grid">
        <div className="stat-card">
          <span className="stat-label">Camera</span>
          <span className={`stat-value ${status?.camera_running ? 'text-green' : 'text-red'}`}>
            {status?.camera_running ? 'Running' : 'Stopped'}
          </span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Recognition model</span>
          <span className="stat-value" style={{fontSize:'0.85rem'}}>{accuracyLabel(status?.recognition_backend)}</span>
          <span className="stat-subvalue">{status?.recognition_mode || 'manual'} mode</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Relay mode</span>
          <span className="stat-value">{status?.relay_mode || '-'}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Pending sessions</span>
          <span className={`stat-value ${status?.pending_sessions > 0 ? 'text-amber' : ''}`}>
            {status?.pending_sessions ?? '-'}
          </span>
        </div>
      </div>

      <div className={`relay-panel ${relayOpen ? 'relay-open' : ''}`}>
        <div>
          <span className="relay-kicker">Firebase relay control</span>
          <h2>{relayOpen ? 'Gate is open' : 'Gate is closed'}</h2>
          <p>
            Mode: {status?.relay_mode || '-'}
            {status?.relay_state?.updated_at ? `, updated ${new Date(status.relay_state.updated_at * 1000).toLocaleTimeString()}` : ''}
          </p>
        </div>
        <div className="relay-actions">
          <button
            className="btn-gate-open"
            onClick={() => handleRelay('open')}
            disabled={loading || relayOpen}
          >
            Open gate
          </button>
          <button
            className="btn-gate-close"
            onClick={() => handleRelay('close')}
            disabled={loading || !relayOpen}
          >
            Close gate
          </button>
        </div>
      </div>

      <div className="dashboard-layout">
        {/* Live feed (Left side) */}
        <div className="camera-card">
          <div className="camera-card-header">
            <span>Live camera feed</span>
            {status?.camera_running && <span className="live-badge">● LIVE</span>}
          </div>
          {status?.camera_running ? (
            streamError ? (
              <div className="camera-placeholder">
                <p>Stream unavailable. Check camera connection.</p>
              </div>
            ) : (
              <img
                ref={imgRef}
                src="/api/stream"
                className="camera-feed"
                alt="Live camera"
                onError={() => setStreamError(true)}
              />
            )
          ) : (
            <div className="camera-placeholder">
              <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" opacity="0.3">
                <path d="M23 7l-7 5 7 5V7z"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/>
              </svg>
              <p>Camera is stopped</p>
            </div>
          )}
          {captureResult && (
            <div className={`capture-result ${captureResult.matched ? 'capture-match' : ''}`}>
              <strong>{captureResult.matched ? 'Matched saved person' : 'No match found'}</strong>
              <span>
                {captureResult.matches?.[0]
                  ? `${captureResult.matches[0].name} (${(captureResult.matches[0].confidence * 100).toFixed(1)}%)`
                  : `${captureResult.detections?.length || 0} face detection(s) checked`}
              </span>
            </div>
          )}
        </div>

        {/* Authorization Panel (Right side) */}
        <div className="auth-panel">
          <div className="camera-card-header">
            <span>Pending Authorizations</span>
          </div>
          <div className="auth-panel-body">
            {sessions.length === 0 ? (
              <div className="authorize-empty">
                <p>No pending authorizations</p>
                <span>Waiting for face detection…</span>
              </div>
            ) : (
              <div className="sessions-list">
                {sessions.map(s => (
                  <SessionCard key={s.session_id} session={s} onAuthorized={refreshSessions} />
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
