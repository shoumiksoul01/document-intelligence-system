import React, { useEffect, useMemo, useState } from 'react'
import { patchInvoice, approveInvoice } from './api.js'

const FIELDS = [
  ['invoice_number', 'Invoice number'], ['invoice_date', 'Invoice date (YYYY-MM-DD)'],
  ['supplier_name', 'Supplier'], ['customer_name', 'Customer'],
  ['subtotal', 'Subtotal'], ['tax', 'Tax'], ['total', 'Total'], ['currency', 'Currency'],
]
const LINE_COLS = [['description', 'Description'], ['quantity', 'Qty'], ['unit_price', 'Unit price'], ['amount', 'Amount']]

const str = (v) => (v === null || v === undefined ? '' : String(v))
const toForm = (inv) => Object.fromEntries(FIELDS.map(([k]) => [k, str(inv[k])]))
const toLines = (inv) => inv.line_items.map((li) => Object.fromEntries(LINE_COLS.map(([k]) => [k, str(li[k])])))

export default function InvoiceEditor({ invoice, onChanged }) {
  const [form, setForm] = useState(toForm(invoice))
  const [lines, setLines] = useState(toLines(invoice))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  // Reset local edits when fresh data arrives from the server.
  useEffect(() => { setForm(toForm(invoice)); setLines(toLines(invoice)) }, [invoice.id, invoice.updated_at])

  const original = useMemo(() => toForm(invoice), [invoice])
  const originalLines = useMemo(() => toLines(invoice), [invoice])
  const changedFields = FIELDS.map(([k]) => k).filter((k) => form[k] !== original[k])
  const linesChanged = JSON.stringify(lines) !== JSON.stringify(originalLines)
  const dirty = changedFields.length > 0 || linesChanged

  const issues = invoice.validation_errors || []
  const byField = (name) => issues.filter((i) => i.field === name)
  const general = issues.filter((i) => !i.field)
  const conf = invoice.confidence || {}
  const evidence = invoice.source_snippets || {}

  async function save() {
    setSaving(true); setError('')
    try {
      const body = Object.fromEntries(changedFields.map((k) => [k, form[k]]))
      if (linesChanged) body.line_items = lines
      await patchInvoice(invoice.id, body)
      await onChanged()
    } catch (e) { setError(e.message) }
    finally { setSaving(false) }
  }

  async function approve() {
    setSaving(true); setError('')
    try { await approveInvoice(invoice.id); await onChanged() }
    catch (e) { setError(e.message) }
    finally { setSaving(false) }
  }

  const setLine = (i, k, v) => setLines(lines.map((l, idx) => (idx === i ? { ...l, [k]: v } : l)))

  return (
    <div className="card">
      <div className="row-between">
        <h3>
          Invoice {invoice.invoice_number || '(no number)'}{' '}
          <span className={`chip chip-${invoice.review_status}`}>{invoice.review_status.replace('_', ' ')}</span>
        </h3>
        <small className="muted">pages {invoice.start_page}–{invoice.end_page}</small>
      </div>

      {issues.length > 0 && (
        <ul className="issues">
          {issues.map((i, n) => (
            <li key={n} className={i.severity}>
              <strong>{i.severity === 'error' ? 'Error' : 'Warning'}:</strong> {i.message}
            </li>
          ))}
        </ul>
      )}

      <div className="grid">
        {FIELDS.map(([k, label]) => {
          const bad = byField(k).some((i) => i.severity === 'error')
          const warn = byField(k).length > 0
          return (
            <label key={k} className={bad ? 'bad' : warn ? 'warn' : ''}>
              <span>
                {label}
                {conf[k] != null && <em title={evidence[k] ? `Source text: ${evidence[k]}` : ''}> · {Math.round(conf[k] * 100)}%</em>}
              </span>
              <input value={form[k]} placeholder={invoice[k] == null && !form[k] ? 'missing' : ''}
                     onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
            </label>
          )
        })}
      </div>

      <h4>Line items</h4>
      <table className="small">
        <thead><tr>{LINE_COLS.map(([, l]) => <th key={l}>{l}</th>)}<th /></tr></thead>
        <tbody>
          {lines.map((l, i) => {
            const rowBad = byField(`line_items[${i + 1}]`).length > 0
            return (
              <tr key={i} className={rowBad ? 'bad-row' : ''}>
                {LINE_COLS.map(([k]) => (
                  <td key={k}><input value={l[k]} onChange={(e) => setLine(i, k, e.target.value)} /></td>
                ))}
                <td><button className="link" title="Remove line" onClick={() => setLines(lines.filter((_, idx) => idx !== i))}>✕</button></td>
              </tr>
            )
          })}
          {!lines.length && <tr><td colSpan="5" className="muted">No line items extracted.</td></tr>}
        </tbody>
      </table>
      <button className="link" onClick={() => setLines([...lines, { description: '', quantity: '', unit_price: '', amount: '' }])}>+ Add line</button>

      {general.length > 0 && <p className="muted">Other notes are listed at the top.</p>}
      {error && <p className="error">{error}</p>}
      <div className="actions">
        <button disabled={!dirty || saving} onClick={save}>{saving ? 'Saving…' : 'Save & re-validate'}</button>
        {dirty && <button className="link" onClick={() => { setForm(original); setLines(originalLines) }}>Discard changes</button>}
        {invoice.review_status !== 'ok' && <button disabled={saving || dirty} onClick={approve} title="Mark as checked even if warnings remain">Approve as is</button>}
      </div>

      {invoice.corrections?.length > 0 && (
        <details>
          <summary>{invoice.corrections.length} manual correction(s)</summary>
          <ul className="small">
            {invoice.corrections.map((c, i) => (
              <li key={i}>{c.field}: <s>{c.old_value ?? '(empty)'}</s> → {c.new_value ?? '(empty)'} <span className="muted">· {new Date(c.created_at).toLocaleString()}</span></li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
