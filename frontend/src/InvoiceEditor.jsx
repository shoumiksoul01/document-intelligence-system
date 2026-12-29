import React, { useEffect, useMemo, useRef, useState } from 'react'
import { answerPayment, patchInvoice, approveInvoice } from './api.js'
import SupplierMessage from './SupplierMessage.jsx'
import { Icon, INVOICE_STATUS, Notice, Status, VatBadge, formatBin, friendly, longDate, money } from './ui.jsx'

const GROUPS = [
  ['Details', [['invoice_number', 'Invoice number'], ['invoice_date', 'Invoice date'], ['supplier_name', 'Supplier'], ['customer_name', 'Customer']]],
  ['Amounts', [['subtotal', 'Subtotal'], ['tax', 'Tax'], ['total', 'Total'], ['currency', 'Currency']]],
]
// Extra fields of a Mushak 6.3, the Bangladesh VAT invoice. The VAT amount itself is the "Tax" field above.
const VAT_GROUP = ['VAT details (Mushak 6.3)', [['supplier_bin', 'Supplier BIN'], ['supplier_address', 'Supplier address'],
  ['customer_bin', 'Buyer BIN'], ['customer_address', 'Buyer address'], ['sd_amount', 'Supplementary duty'], ['vat_rate', 'VAT rate (%)']]]
const FIELDS = [...GROUPS, VAT_GROUP].flatMap(([, f]) => f)
const LABELS = { ...Object.fromEntries(FIELDS), paid_by_bank: 'Paid through a bank' }
const PAID = [[true, 'Yes'], [false, 'No'], [null, 'Not answered']]
const NUMERIC = ['subtotal', 'tax', 'total', 'sd_amount', 'vat_rate']
const BINS = ['supplier_bin', 'customer_bin']
const LINE_COLS = [['description', 'Description'], ['quantity', 'Quantity'], ['unit_price', 'Unit price'], ['amount', 'Amount']]

const str = (v) => (v === null || v === undefined ? '' : String(v))
// The database returns 2.0000; show 2 for quantities and 50.00 for prices.
const tidy = (key, v) => {
  const s = str(v)
  if (s === '' || !Number.isFinite(Number(s))) return s
  const n = Number(s)
  if (key === 'quantity') return String(n)
  // Money always shows two decimals, unless the value really has more.
  return Number(n.toFixed(2)) === n ? n.toFixed(2) : String(n)
}
const shown = (k, v) => (BINS.includes(k) ? formatBin(v) : NUMERIC.includes(k) ? tidy(k, v) : str(v))
const toForm = (inv) => Object.fromEntries(FIELDS.map(([k]) => [k, shown(k, inv[k])]))
const toLines = (inv) => inv.line_items.map((li) => Object.fromEntries(LINE_COLS.map(([k]) => [k, tidy(k, li[k])])))

// Backend messages name database fields; show the words used on screen.
const plain = (message) => {
  const missing = /ield '(\w+)' is missing/.exec(message)
  if (missing) return `${LABELS[missing[1]] || missing[1]} is missing`
  return Object.entries(LABELS)
    .reduce((m, [k, l]) => m.replaceAll(`'${k}'`, l.toLowerCase()), message)
    .replace(/(\d\.\d\d)00\b/g, '$1')
}

function sureness(c) {
  if (c >= 0.85) return ['high', 'Sure']
  if (c >= 0.6) return ['mid', 'Fairly sure']
  return ['low', 'Unsure']
}

export default function InvoiceEditor({ invoice, onChanged, setDirty, onFocusField }) {
  const [form, setForm] = useState(() => toForm(invoice))
  const [lines, setLines] = useState(() => toLines(invoice))
  const [saving, setSaving] = useState('')
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const card = useRef()

  // Reset local edits when fresh data arrives from the server.
  useEffect(() => { setForm(toForm(invoice)); setLines(toLines(invoice)) }, [invoice.id, invoice.updated_at])

  const original = useMemo(() => toForm(invoice), [invoice])
  const originalLines = useMemo(() => toLines(invoice), [invoice])
  const changedFields = FIELDS.map(([k]) => k).filter((k) => form[k] !== original[k])
  const linesChanged = JSON.stringify(lines) !== JSON.stringify(originalLines)
  const dirty = changedFields.length > 0 || linesChanged

  useEffect(() => { setDirty(invoice.id, dirty); return () => setDirty(invoice.id, false) }, [dirty, invoice.id, setDirty])

  const issues = invoice.validation_errors || []
  const byField = (name) => issues.filter((i) => i.field === name)
  const errors = issues.filter((i) => i.severity === 'error').length
  const conf = invoice.confidence || {}
  const evidence = invoice.source_snippets || {}
  const corrected = new Set((invoice.corrections || []).map((c) => c.field))
  const needsCheck = invoice.review_status === 'needs_review'

  const show = (label, value, snippet) =>
    onFocusField({ label, value, evidence: snippet, start: invoice.start_page, end: invoice.end_page })

  function jump(field) {
    const line = /^line_items\[(\d+)\]/.exec(field || '')
    const el = card.current.querySelector(line ? `[data-line="${line[1]}"] input` : `[data-field="${field}"]`)
    el?.focus()
    el?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }

  async function act(kind, work, done) {
    setSaving(kind); setError(''); setSaved('')
    try { await work(); await onChanged(); setSaved(done) }
    catch (e) { setError(friendly(e)) }
    finally { setSaving('') }
  }

  const save = () => act('save', () => {
    const body = Object.fromEntries(changedFields.map((k) => [k, form[k]]))
    if (linesChanged) body.line_items = lines
    return patchInvoice(invoice.id, body)
  }, 'Saved and checked again.')

  const approve = () => {
    if (errors && !window.confirm(`This invoice still has ${errors} problem${errors > 1 ? 's' : ''}. Approve it anyway?`)) return
    act('approve', () => approveInvoice(invoice.id), 'Approved.')
  }

  const pay = (answer) => act('pay', () => answerPayment(invoice.id, answer), '')

  const setLine = (i, k, v) => setLines(lines.map((l, idx) => (idx === i ? { ...l, [k]: v } : l)))

  return (
    <article className="sheet invoice" ref={card}>
      <header className="invoice-head">
        <div>
          <h2>{invoice.invoice_number ? `Invoice ${invoice.invoice_number}` : 'Invoice without a number'}</h2>
          <small>{invoice.start_page === invoice.end_page ? `Page ${invoice.start_page}` : `Pages ${invoice.start_page} to ${invoice.end_page}`}</small>
        </div>
        <div className="invoice-total">
          {invoice.total != null && <strong>{money(invoice.total, invoice.currency)}</strong>}
          <Status status={invoice.review_status} labels={INVOICE_STATUS} />
        </div>
      </header>

      {invoice.is_mushak63 && invoice.vat && (
        <section className={`vat-result ${invoice.vat.status}`} aria-label="VAT credit">
          <div className="vat-head">
            <h3>VAT credit</h3>
            <VatBadge status={invoice.vat.status} />
            {invoice.vat.claim_by && invoice.vat.status !== 'at_risk' && <span className="claim-by">Claim by {longDate(invoice.vat.claim_by)}</span>}
          </div>
          {invoice.vat.reasons.length > 0 && (
            <ul>
              {invoice.vat.reasons.map((r, n) => (
                <li key={n} className={r.level}>
                  <span className="dot" aria-label={r.level === 'at_risk' ? 'Problem' : 'Warning'} />
                  <span>{r.message}</span>
                  {r.field && <button type="button" className="text-btn" onClick={() => jump(r.field)}>Show</button>}
                </li>
              ))}
            </ul>
          )}
          {invoice.vat.asks_payment && (
            <div className="payment">
              <span id={`paid-${invoice.id}`}>Was this paid through a bank or mobile banking?</span>
              <div className="segments" role="group" aria-labelledby={`paid-${invoice.id}`}>
                {PAID.map(([answer, label], n) => (
                  <button key={label} type="button" data-field={n === 0 ? 'paid_by_bank' : undefined}
                          aria-pressed={(invoice.paid_by_bank ?? null) === answer} disabled={!!saving || dirty}
                          onClick={() => pay(answer)}>{label}</button>
                ))}
              </div>
              {dirty && <small>Save or discard your changes first.</small>}
            </div>
          )}
          {invoice.vat.supplier_message && !dirty && (
            <SupplierMessage key={`${invoice.id}-${invoice.updated_at}`} message={invoice.vat.supplier_message} />
          )}
          <p className="hint">{invoice.vat.status === 'safe' ? 'Passed our checks.' : 'A screening check.'} This is not tax advice.</p>
        </section>
      )}
      {!invoice.is_mushak63 && invoice.currency === 'BDT' && (
        <p className="hint vat-none">Not a Mushak 6.3 VAT invoice, so there is no VAT credit check.</p>
      )}

      {needsCheck && issues.length > 0 && (
        <section className="to-check">
          <h3>What to check</h3>
          <ul>
            {issues.map((i, n) => (
              <li key={n} className={i.severity}>
                <span className="dot" aria-label={i.severity === 'error' ? 'Problem' : 'Warning'} />
                <span>{plain(i.message)}</span>
                {i.field && <button className="text-btn" onClick={() => jump(i.field)}>Show</button>}
              </li>
            ))}
          </ul>
          <p className="hint">Compare with the document text. Fix wrong values and save, or approve if they are right.</p>
        </section>
      )}

      <form onSubmit={(e) => { e.preventDefault(); if (dirty && !saving) save() }}>
        {(invoice.is_mushak63 ? [...GROUPS, VAT_GROUP] : GROUPS).map(([title, fields]) => (
          <fieldset key={title}>
            <legend>{title}</legend>
            <div className="fields">
              {fields.map(([k, label]) => {
                const found = byField(k)
                const bad = found.some((i) => i.severity === 'error')
                const level = !needsCheck ? '' : bad ? 'bad' : found.length ? 'warn' : ''
                const sure = conf[k] != null && !corrected.has(k) && !changedFields.includes(k) ? sureness(conf[k]) : null
                return (
                  <label key={k} className={`field ${level} ${changedFields.includes(k) ? 'edited' : ''} ${NUMERIC.includes(k) ? 'num' : ''}`}>
                    <span>
                      {label}
                      {changedFields.includes(k) ? <em className="sure edited">Edited</em>
                        : sure && <em className={`sure ${sure[0]}`} title={`${Math.round(conf[k] * 100)}% confidence`}>{sure[1]}</em>}
                    </span>
                    <input data-field={k} value={form[k]}
                           type={k === 'invoice_date' ? 'date' : 'text'}
                           inputMode={NUMERIC.includes(k) ? 'decimal' : undefined}
                           placeholder="Not found"
                           onFocus={() => show(label, k === 'invoice_date' ? '' : form[k], evidence[k])}
                           onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
                  </label>
                )
              })}
            </div>
          </fieldset>
        ))}

        <fieldset>
          <legend>Items</legend>
          <div className="lines">
            {lines.length > 0 && (
              <div className="line line-head" aria-hidden="true">{LINE_COLS.map(([k, l]) => <span key={k} className={k}>{l}</span>)}<span /></div>
            )}
            {lines.map((l, i) => (
              <div key={i} className={`line ${needsCheck && byField(`line_items[${i + 1}]`).length ? 'bad' : ''}`} data-line={i + 1}>
                {LINE_COLS.map(([k, label]) => (
                  <input key={k} className={k} value={l[k]} aria-label={`${label}, item ${i + 1}`} placeholder={label}
                         inputMode={k === 'description' ? undefined : 'decimal'}
                         onFocus={() => show(`${label}, item ${i + 1}`, l[k])}
                         onChange={(e) => setLine(i, k, e.target.value)} />
                ))}
                <button type="button" className="icon-btn" aria-label={`Remove item ${i + 1}`} title="Remove item"
                        onClick={() => setLines(lines.filter((_, idx) => idx !== i))}><Icon name="close" size={16} /></button>
              </div>
            ))}
            {!lines.length && <p className="hint">No items were found.</p>}
          </div>
          <button type="button" className="text-btn" onClick={() => setLines([...lines, { description: '', quantity: '', unit_price: '', amount: '' }])}>
            <Icon name="plus" size={16} />Add item
          </button>
        </fieldset>

        {error && <Notice>{error}</Notice>}

        <div className={`actions ${dirty ? 'dirty' : ''}`}>
          {dirty ? (
            <>
              <button className="btn primary" disabled={!!saving}>{saving === 'save' ? 'Saving…' : 'Save changes'}</button>
              <button type="button" className="btn" onClick={() => { setForm(original); setLines(originalLines); setError('') }}>Discard</button>
              <span className="hint">Saving runs the checks again.</span>
            </>
          ) : needsCheck ? (
            <button type="button" className="btn approve" disabled={!!saving} onClick={approve}>
              <Icon name="tick" size={16} />{saving === 'approve' ? 'Approving…' : 'Approve as correct'}
            </button>
          ) : <span className="hint">Edit any value to correct it.</span>}
          <span className="saved" role="status">{!dirty && saved}</span>
        </div>
      </form>

      {invoice.corrections?.length > 0 && (
        <details className="corrections">
          <summary>Change history ({invoice.corrections.length})</summary>
          <ul>
            {invoice.corrections.map((c, i) => (
              <li key={i}>
                {c.field === 'line_items' ? 'Items were edited' : <>{LABELS[c.field] || c.field}: <s>{BINS.includes(c.field) ? formatBin(c.old_value) || 'empty' : c.old_value ?? 'empty'}</s> changed to <strong>{BINS.includes(c.field) ? formatBin(c.new_value) || 'empty' : c.new_value ?? 'empty'}</strong></>}
                <small>{new Date(c.created_at).toLocaleString()}</small>
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  )
}
