// Small shared pieces: icons, status labels and formatting helpers.
import React from 'react'

const PATHS = {
  sum: 'M17 5H7l6 7-6 7h10',
  business: 'M4 21V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v16M15 10h4a1 1 0 0 1 1 1v10M3 21h18M8 8h3M8 12h3M8 16h3',
  files: 'M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8zM14 3v5h5M8 13h8M8 17h5',
  check: 'M9 11l3 3 8-8M20 12v7a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h10',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
  upload: 'M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3',
  back: 'M15 5l-7 7 7 7',
  next: 'M9 5l7 7-7 7',
  retry: 'M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7',
  close: 'M6 6l12 12M18 6L6 18',
  plus: 'M12 5v14M5 12h14',
  exit: 'M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 8l-4 4 4 4M6 12h10',
  alert: 'M12 4l9 16H3zM12 10v4M12 17v.5',
  tick: 'M5 12l5 5L19 7',
}

// A BIN is stored as 13 digits and printed on invoices as 9-4.
export const formatBin = (v) => String(v ?? '').replace(/^(\d{9})(\d{4})$/, '$1-$2')

// The VAT credit result of a Mushak 6.3 invoice. The server works it out; these are the words for it.
export const VAT_LABELS = { safe: 'Safe to claim', check: 'Needs checking', at_risk: 'At risk' }
export const VatBadge = ({ status }) => <span className={`status vat-${status}`}>{VAT_LABELS[status]}</span>

export function Icon({ name, size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name]} /></svg>
  )
}

export const DOC_STATUS = {
  queued: 'Waiting', processing: 'Reading', done: 'Ready', needs_review: 'Check needed', failed: 'Failed',
}
export const INVOICE_STATUS = {
  ok: 'Approved', corrected: 'Corrected', needs_review: 'Check needed', pending: 'Pending',
}

export function Status({ status, labels = DOC_STATUS }) {
  return <span className={`status status-${status}`}>{labels[status] || status}</span>
}

export const isRunning = (d) => d && (d.status === 'queued' || d.status === 'processing')

export function money(value, currency) {
  if (value === null || value === undefined || value === '') return ''
  const n = Number(value)
  const text = Number.isFinite(n) ? n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : value
  return currency ? `${text} ${currency}` : text
}

export const longDate = (iso) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })

export function when(iso) {
  const d = new Date(iso)
  const mins = Math.round((Date.now() - d.getTime()) / 60000)
  if (mins < 1) return 'Just now'
  if (mins < 60) return `${mins} min ago`
  if (mins < 24 * 60) return `${Math.round(mins / 60)} h ago`
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

// Turn technical request errors into something a person can act on.
export function friendly(error) {
  const m = String(error?.message || error)
  if (/failed to fetch|networkerror|load failed/i.test(m)) return 'Cannot reach the server. Check that it is running, then try again.'
  return m.replace(/^\d{3}:\s*/, '')
}

export function Notice({ kind = 'error', children, onClose }) {
  return (
    <div className={`notice notice-${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
      <Icon name={kind === 'success' ? 'tick' : 'alert'} />
      <div>{children}</div>
      {onClose && <button className="icon-btn" aria-label="Dismiss" onClick={onClose}><Icon name="close" size={16} /></button>}
    </div>
  )
}

export function Loading({ label = 'Loading' }) {
  return <div className="loading" role="status"><span className="spinner" />{label}…</div>
}

export function Empty({ title, children }) {
  return <div className="empty"><strong>{title}</strong>{children && <p>{children}</p>}</div>
}
