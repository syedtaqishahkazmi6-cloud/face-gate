// src/App.jsx
import { useState, useEffect } from 'react'
import { BrowserRouter, Routes, Route, NavLink, Navigate } from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import People from './pages/People'
import Logs from './pages/Logs'
import Authorize from './pages/Authorize'
import Login from './pages/Login'
import './styles.css'

function RequireAdmin({ children }) {
  const token = localStorage.getItem('admin_token')
  if (!token) return <Navigate to="/login" replace />
  return children
}

function Layout({ children }) {
  const [status, setStatus] = useState(null)

  useEffect(() => {
    fetch('/api/status').then(r => r.json()).then(setStatus).catch(() => {})
    const t = setInterval(() => {
      fetch('/api/status').then(r => r.json()).then(setStatus).catch(() => {})
    }, 5000)
    return () => clearInterval(t)
  }, [])

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-brand">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
          </svg>
          <span>Face Gate</span>
        </div>
        <nav className="topbar-nav">
          <NavLink to="/dashboard">Dashboard</NavLink>
          <NavLink to="/people">People</NavLink>
          <NavLink to="/logs">Logs</NavLink>
          <NavLink to="/authorize">Authorize</NavLink>
        </nav>
        <div className="topbar-status">
          {status && (
            <>
              <span className={`status-dot ${status.camera_running ? 'green' : 'red'}`}/>
              <span>{status.recognition_backend}</span>
              {status.pending_sessions > 0 && (
                <span className="badge-alert">{status.pending_sessions} pending</span>
              )}
            </>
          )}
        </div>
      </header>
      <main className="main-content">{children}</main>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/authorize" element={<Authorize />} />
        {/* Public Routes */}
        <Route path="/dashboard" element={<Layout><Dashboard /></Layout>} />
        
        {/* Admin Routes */}
        <Route path="/*" element={
          <RequireAdmin>
            <Layout>
              <Routes>
                <Route path="/people" element={<People />} />
                <Route path="/logs" element={<Logs />} />
                <Route path="*" element={<Navigate to="/dashboard" replace />} />
              </Routes>
            </Layout>
          </RequireAdmin>
        } />
      </Routes>
    </BrowserRouter>
  )
}
