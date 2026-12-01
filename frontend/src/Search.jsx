import React, { useState } from 'react'
import { searchInvoices, semanticSearch } from './api.js'

const EMPTY = { q: '', supplier: '', status: '', date_from: '', date_to: '', min_total: '', max_total: '' }

export default function Search({ onOpenDoc }) {
  const [mode, setMode] = useState('keyword')
  const [f, setF] = useState(EMPTY)
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function run(e) {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      setRows(mode === 'keyword' ? await searchInvoices({ ...f, limit: 100 }) : await semanticSearch(f.q))
    } catch (err) { setError(err.message); setRows(null) }
    finally { setBusy(false) }
  }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  return (
    <section>
      <div className="tabs">
        <button className={mode === 'keyword' ? 'active' : ''} onClick={() => { setMode('keyword'); setRows(null) }}>Keyword & filters</button>
        <button className={mode === 'semantic' ? 'active' : ''} onClick={() => { setMode('semantic'); setRows(null) }}>Semantic (meaning)</button>
      </div>
      <form onSubmit={run} className="grid">
        <label><span>{mode === 'keyword' ? 'Keyword' : 'Describe what you are looking for'}</span>
          <input value={f.q} onChange={set('q')} placeholder={mode === 'keyword' ? 'invoice number, supplier, text…' : 'e.g. monthly cleaning services for the Dhaka office'} />
        </label>
        {mode === 'keyword' && (
          <>
            <label><span>Supplier</span><input value={f.supplier} onChange={set('supplier')} /></label>
            <label><span>Status</span>
              <select value={f.status} onChange={set('status')}>
                <option value="">Any</option><option value="ok">OK</option><option value="needs_review">Needs review</option>
                <option value="corrected">Corrected</option>
              </select>
            </label>
            <label><span>Date from</span><input type="date" value={f.date_from} onChange={set('date_from')} /></label>
            <label><span>Date to</span><input type="date" value={f.date_to} onChange={set('date_to')} /></label>
            <label><span>Min total</span><input type="number" step="0.01" value={f.min_total} onChange={set('min_total')} /></label>
            <label><span>Max total</span><input type="number" step="0.01" value={f.max_total} onChange={set('max_total')} /></label>
          </>
        )}
        <div className="actions"><button disabled={busy || (mode === 'semantic' && f.q.trim().length < 2)}>{busy ? 'Searching…' : 'Search'}</button>
          <button type="button" className="link" onClick={() => { setF(EMPTY); setRows(null) }}>Clear</button></div>
      </form>
      {error && <p className="error">{error}</p>}

      {rows && mode === 'keyword' && (
        <table>
          <thead><tr><th>Invoice</th><th>Supplier</th><th>Customer</th><th>Date</th><th>Total</th><th>Status</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="click" onClick={() => onOpenDoc(r.document_id)}>
                <td>{r.invoice_number}</td><td>{r.supplier_name}</td><td>{r.customer_name}</td><td>{r.invoice_date}</td>
                <td>{r.total != null ? `${r.total} ${r.currency || ''}` : ''}</td><td>{r.review_status}</td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan="6" className="muted">No matches.</td></tr>}
          </tbody>
        </table>
      )}
      {rows && mode === 'semantic' && (
        <div>
          {rows.map((r, i) => (
            <div key={i} className="card click" onClick={() => onOpenDoc(r.document_id)}>
              <div className="row-between"><strong>{r.original_name} · page {r.page_number}</strong><small>{(r.score * 100).toFixed(0)}% match</small></div>
              <p className="snippet">{r.content}</p>
            </div>
          ))}
          {!rows.length && <p className="muted">No matches.</p>}
        </div>
      )}
    </section>
  )
}
