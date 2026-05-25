// src/pages/Login.jsx
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

export default function Login() {
  const [token, setToken] = useState('')
  const [error, setError] = useState('')
  const navigate = useNavigate()

  const handleLogin = async () => {
    setError('')
    try {
      const res = await fetch('/api/auth/verify', { headers: { 'x-admin-token': token } })
      if (res.ok) {
        localStorage.setItem('admin_token', token)
        navigate('/dashboard')
      } else {
        setError('Invalid admin token')
      }
    } catch {
      setError('Could not connect to backend')
    }
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-logo">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
          </svg>
        </div>
        <h1>Face Gate Access</h1>
        <p>Enter your admin token to continue</p>
        <input
          type="password"
          placeholder="Admin token"
          value={token}
          onChange={e => setToken(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && handleLogin()}
          className="login-input"
          autoFocus
        />
        {error && <p className="form-error">{error}</p>}
        <button className="btn-primary btn-block" onClick={handleLogin}>Sign in</button>
      </div>
    </div>
  )
}
