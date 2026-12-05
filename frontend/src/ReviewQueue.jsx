import React, { useEffect, useState } from 'react'
import { searchInvoices, getInvoice } from './api.js'
import { Empty, Icon, Loading, Notice, friendly, money } from './ui.jsx'

const REASONS = 30   // fetch the reasons for the first invoices only, to keep the screen quick

const REASON = {
  missing_field: 'Missing information', total_mismatch: 'Total does not add up', subtotal_mismatch: 'Subtotal does not match items',
  line_item_mismatch: 'An item is calculated wrongly', duplicate_invoice: 'Duplicate invoice', possible_duplicate: 'Possible duplicate',
  low_confidence: 'Unsure reading', extraction_warning: 'A value could not be confirmed', negative_amount: 'Negative amount',
  zero_total: 'Total is zero', tax_exceeds_subtotal: 'Tax looks too high', future_date: 'Date is in the future', old_date: 'Very old date',
}

export default function ReviewQueue({ onOpenDoc }) {
  const [rows, setRows] = useState(null)
  const [reasons, setReasons] = useState({})
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    searchInvoices({ status: 'needs_review', limit: 200 })
      .then((list) => {
        if (!alive) return
        setRows(list)
        list.slice(0, REASONS).forEach((r) => getInvoice(r.id).then((inv) => {
          const names = [...new Set((inv.validation_errors || []).map((e) => REASON[e.rule] || e.rule))]
          if (alive) setReasons((all) => ({ ...all, [r.id]: names }))
        }).catch(() => {}))
      })
      .catch((e) => setError(friendly(e)))
    return () => { alive = false }
  }, [])

  return (
    <>
      <header className="page-head split">
        <div>
          <h1>To check</h1>
          <p>{rows?.length ? `${rows.length} invoice${rows.length > 1 ? 's need' : ' needs'} a person to look.` : 'Invoices that need a person to look.'}</p>
        </div>
        {rows?.length > 0 && <button className="btn primary" onClick={() => onOpenDoc(rows[0].document_id)}>Start checking<Icon name="next" size={16} /></button>}
      </header>
      {error && <Notice>{error}</Notice>}
      {rows === null ? (!error && <Loading />) : (
        <section className="sheet">
          {rows.length === 0 ? <Empty title="All caught up">No invoice is waiting for a check.</Empty> : (
            <ul className="rows">
              {rows.map((r) => (
                <li key={r.id}>
                  <button className="row review-row" onClick={() => onOpenDoc(r.document_id)}>
                    <span className="row-main">
                      <strong>{r.supplier_name || 'Supplier not found'}</strong>
                      <small>{r.invoice_number || 'No invoice number'}{r.invoice_date ? `, dated ${r.invoice_date}` : ''}</small>
                    </span>
                    <span className="reasons">{(reasons[r.id] || []).slice(0, 3).map((x) => <span key={x}>{x}</span>)}
                      {(reasons[r.id] || []).length > 3 && <small>+{reasons[r.id].length - 3} more</small>}</span>
                    <span className="amount">{money(r.total, r.currency)}</span>
                    <Icon name="next" size={16} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </>
  )
}
