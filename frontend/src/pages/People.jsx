// src/pages/People.jsx
import { useState, useEffect } from 'react'
import { getPeople, deletePerson, createPerson, uploadPhoto } from '../lib/api'

function EnrollModal({ onClose, onSaved }) {
  const [form, setForm] = useState({ person_id: '', name: '', card_id: '', phone: '', pin: '' })
  const [photo, setPhoto] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }))

  const handleSubmit = async () => {
    if (!form.person_id || !form.name) { setError('Person ID and Name are required'); return }
    setLoading(true); setError('')
    try {
      const fd = new FormData()
      Object.entries(form).forEach(([k, v]) => fd.append(k, v))
      if (photo) fd.append('photo', photo)
      await createPerson(fd)
      onSaved()
      onClose()
    } catch (e) { setError(e.message) }
    finally { setLoading(false) }
  }

  return (
    <div className="modal-backdrop">
      <div className="modal">
        <div className="modal-header">
          <h2>Enroll new person</h2>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          {[
            ['person_id', 'Person ID', 'P001'],
            ['name', 'Full name', 'Ali Khan'],
            ['card_id', 'ID card number', '35202-1234567-1'],
            ['phone', 'Phone', '+92 300 1234567'],
            ['pin', 'PIN', '1234'],
          ].map(([key, label, ph]) => (
            <label key={key} className="form-field">
              <span>{label}</span>
              <input
                type={key === 'pin' ? 'password' : 'text'}
                placeholder={ph}
                value={form[key]}
                onChange={e => set(key, e.target.value)}
              />
            </label>
          ))}
          <label className="form-field">
            <span>Profile photo</span>
            <input type="file" accept="image/*" onChange={e => setPhoto(e.target.files[0])} />
          </label>
          {error && <p className="form-error">{error}</p>}
        </div>
        <div className="modal-footer">
          <button onClick={onClose}>Cancel</button>
          <button className="btn-primary" onClick={handleSubmit} disabled={loading}>
            {loading ? 'Enrolling…' : 'Enroll'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function People() {
  const [people, setPeople] = useState([])
  const [loading, setLoading] = useState(true)
  const [showModal, setShowModal] = useState(false)
  const [msg, setMsg] = useState('')

  const flash = (t) => { setMsg(t); setTimeout(() => setMsg(''), 3000) }
  const refresh = () => getPeople().then(r => setPeople(r.people || [])).finally(() => setLoading(false))

  useEffect(() => { refresh() }, [])

  const handleDelete = async (id, name) => {
    if (!confirm(`Delete ${name}? This cannot be undone.`)) return
    await deletePerson(id)
    flash(`${name} removed`)
    refresh()
  }

  return (
    <div className="page">
      <div className="page-header">
        <h1>Enrolled people</h1>
        <div className="actions">
          {msg && <span className="flash">{msg}</span>}
          <button className="btn-primary" onClick={() => setShowModal(true)}>+ Enroll person</button>
        </div>
      </div>

      {loading ? <div className="spinner" /> : (
        <div className="people-grid">
          {people.length === 0 && (
            <div className="empty-state">
              <p>No people enrolled yet.</p>
              <button className="btn-primary" onClick={() => setShowModal(true)}>Enroll first person</button>
            </div>
          )}
          {people.map(p => (
            <div key={p.person_id} className="person-card">
              {p.profile_photo_url ? (
                <img src={p.profile_photo_url} className="person-photo" alt={p.name} />
              ) : (
                <div className="person-avatar">{(p.name || '?')[0].toUpperCase()}</div>
              )}
              <div className="person-info">
                <h3>{p.name}</h3>
                <span className="person-id">{p.person_id}</span>
                {p.card_id && <span>{p.card_id}</span>}
                {p.phone && <span>{p.phone}</span>}
              </div>
              <button className="btn-icon-danger" onClick={() => handleDelete(p.person_id, p.name)} title="Remove">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6m4-6v6"/><path d="M9 6V4h6v2"/>
                </svg>
              </button>
            </div>
          ))}
        </div>
      )}

      {showModal && (
        <EnrollModal onClose={() => setShowModal(false)} onSaved={refresh} />
      )}
    </div>
  )
}
