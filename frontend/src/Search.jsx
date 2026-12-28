import React, { useState } from 'react'
import { searchInvoices, semanticSearch } from './api.js'
import { Empty, Icon, INVOICE_STATUS, Notice, Status, VAT_LABELS, VatBadge, friendly, money } from './ui.jsx'

const EMPTY = { q: '', supplier: '', status: '', vat: '', date_from: '', date_to: '', min_total: '', max_total: '' }
const EXAMPLES = ['monthly cleaning services', 'medical gloves and sanitizer', 'internet and office costs']

// Keeps the last search while you open a result and come back.
let memory = { mode: 'keyword', f: EMPTY, rows: null, more: false }

export default function Search({ onOpenDoc }) {
  const [state, setState] = useState(memory)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const { mode, f, rows, more } = state
  const update = (patch) => setState((s) => (memory = { ...s, ...patch }))
  const set = (k) => (e) => update({ f: { ...f, [k]: e.target.value } })
  const filters = Object.entries(f).filter(([k, v]) => k !== 'q' && v !== '').length

  async function run(filtersNow = f) {
    if (mode === 'semantic' && filtersNow.q.trim().length < 2) { setError('Type at least two characters.'); return }
    setBusy(true); setError('')
    try {
      update({ rows: mode === 'keyword' ? await searchInvoices({ ...filtersNow, limit: 100 }) : await semanticSearch(filtersNow.q) })
    } catch (e) { setError(friendly(e)); update({ rows: null }) }
    finally { setBusy(false) }
  }

  const switchMode = (m) => { update({ mode: m, rows: null }); setError('') }

  return (
    <>
      <header className="page-head">
        <h1>Search</h1>
        <p>Find any invoice you have uploaded.</p>
      </header>

      <div className="segments mode" role="group" aria-label="Search type">
        <button aria-pressed={mode === 'keyword'} onClick={() => switchMode('keyword')}>By words and filters</button>
        <button aria-pressed={mode === 'semantic'} onClick={() => switchMode('semantic')}>By meaning</button>
      </div>

      <form className="sheet pad search-form" onSubmit={(e) => { e.preventDefault(); run() }}>
        <div className="search-bar">
          <input type="search" value={f.q} onChange={set('q')} autoFocus
                 aria-label={mode === 'keyword' ? 'Search words' : 'Describe what you are looking for'}
                 placeholder={mode === 'keyword' ? 'Invoice number, supplier, or any word on the page' : 'Describe it in your own words'} />
          <button className="btn primary" disabled={busy}><Icon name="search" size={16} />{busy ? 'Searching…' : 'Search'}</button>
        </div>

        {mode === 'keyword' ? (
          <>
            <button type="button" className="text-btn" aria-expanded={more} onClick={() => update({ more: !more })}>
              {more ? 'Hide filters' : 'Show filters'}{filters ? ` (${filters} in use)` : ''}
            </button>
            {more && (
              <div className="fields filters">
                <label className="field"><span>Supplier</span><input value={f.supplier} onChange={set('supplier')} /></label>
                <label className="field"><span>Status</span>
                  <select value={f.status} onChange={set('status')}>
                    <option value="">Any status</option><option value="needs_review">Check needed</option>
                    <option value="ok">Approved</option><option value="corrected">Corrected</option>
                  </select>
                </label>
                <label className="field"><span>VAT credit</span>
                  <select value={f.vat} onChange={set('vat')}>
                    <option value="">Any result</option>
                    {Object.entries(VAT_LABELS).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
                  </select>
                </label>
                <label className="field"><span>Dated from</span><input type="date" value={f.date_from} onChange={set('date_from')} /></label>
                <label className="field"><span>Dated to</span><input type="date" value={f.date_to} onChange={set('date_to')} /></label>
                <label className="field"><span>Total at least</span><input type="number" step="0.01" value={f.min_total} onChange={set('min_total')} /></label>
                <label className="field"><span>Total at most</span><input type="number" step="0.01" value={f.max_total} onChange={set('max_total')} /></label>
              </div>
            )}
          </>
        ) : (
          <div className="examples"><span>Try:</span>
            {EXAMPLES.map((x) => (
              <button type="button" key={x} onClick={() => { const next = { ...f, q: x }; update({ f: next }); run(next) }}>{x}</button>
            ))}
          </div>
        )}
        {(f.q || filters > 0 || rows) && (
          <button type="button" className="text-btn clear" onClick={() => { update({ f: EMPTY, rows: null }); setError('') }}>Clear search</button>
        )}
      </form>

      {error && <Notice>{error}</Notice>}

      {rows && (
        <section className="sheet">
          <p className="result-count" role="status">{rows.length} result{rows.length === 1 ? '' : 's'}</p>
          {rows.length === 0 && <Empty title="Nothing found">Try fewer words or remove a filter.</Empty>}
          <ul className="rows">
            {mode === 'keyword' ? rows.map((r) => (
              <li key={r.id}>
                <button className="row result-row" onClick={() => onOpenDoc(r.document_id)}>
                  <span className="row-main">
                    <strong>{r.supplier_name || 'Supplier not found'}</strong>
                    <small>{r.invoice_number || 'No invoice number'}{r.invoice_date ? `, dated ${r.invoice_date}` : ''}{r.customer_name ? `, for ${r.customer_name}` : ''}</small>
                  </span>
                  <span className="amount">{money(r.total, r.currency)}</span>
                  <span className="badges">
                    <Status status={r.review_status} labels={INVOICE_STATUS} />
                    {r.vat && <VatBadge status={r.vat.status} />}
                  </span>
                  <Icon name="next" size={16} />
                </button>
              </li>
            )) : rows.map((r, i) => (
              <li key={i}>
                <button className="row passage" onClick={() => onOpenDoc(r.document_id)}>
                  <span className="row-main">
                    <strong>{r.original_name}, page {r.page_number}</strong>
                    <span>{r.content}</span>
                  </span>
                  <span className="match" title="How close the meaning is">{Math.max(0, Math.round(r.score * 100))}% match</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}
