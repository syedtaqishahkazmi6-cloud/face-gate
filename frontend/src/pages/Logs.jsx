// src/pages/Logs.jsx
import { useState, useEffect } from 'react'
import { getLogs } from '../lib/api'

function typeTag(type) {
  if (type === 'access_granted') return <span className="tag-green">Granted</span>
  if (type === 'access_denied') return <span className="tag-red">Denied</span>
  return <span className="tag-gray">{type}</span>
}

export default function Logs() {
  const [logs, setLogs] = useState([])
  const [loading, setLoading] = useState(true)

  const refresh = () =>
    getLogs(100).then(r => setLogs(r.logs || [])).finally(() => setLoading(false))

  useEffect(() => {
    refresh()
    const t = setInterval(refresh, 10000)
    return () => clearInterval(t)
  }, [])

  return (
    <div className="page">
      <div className="page-header">
        <h1>Access logs</h1>
        <button onClick={refresh}>Refresh</button>
      </div>

      {loading ? <div className="spinner" /> : (
        <div className="logs-table-wrap">
          <table className="logs-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Result</th>
                <th>Person</th>
                <th>Confidence</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {logs.length === 0 && (
                <tr><td colSpan={5} style={{textAlign:'center',opacity:0.5,padding:'2rem'}}>No events yet</td></tr>
              )}
              {logs.map(l => (
                <tr key={l.event_id}>
                  <td className="log-ts">{new Date(l.ts * 1000).toLocaleString()}</td>
                  <td>{typeTag(l.type)}</td>
                  <td>{l.name || l.person_id || '—'}</td>
                  <td>{l.confidence ? `${(l.confidence * 100).toFixed(1)}%` : '—'}</td>
                  <td>{l.reason || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
