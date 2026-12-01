import React, { useEffect, useState } from 'react'
import { searchInvoices } from './api.js'

export default function ReviewQueue({ onOpenDoc }) {
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    searchInvoices({ status: 'needs_review', limit: 200 })
      .then(setRows).catch((e) => setError(e.message)).finally(() => setLoading(false))
  }, [])

  return (
    <section>
      <h2>Invoices that need a person to check them</h2>
      {error && <p className="error">{error}</p>}
      {loading ? <p>Loading…</p> : (
        <table>
          <thead><tr><th>Invoice</th><th>Supplier</th><th>Date</th><th>Total</th><th>Document</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="click" onClick={() => onOpenDoc(r.document_id)}>
                <td>{r.invoice_number || <em>missing</em>}</td>
                <td>{r.supplier_name || <em>missing</em>}</td>
                <td>{r.invoice_date || ''}</td>
                <td>{r.total != null ? `${r.total} ${r.currency || ''}` : ''}</td>
                <td>#{r.document_id}</td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan="5" className="muted">Nothing to review. 🎉</td></tr>}
          </tbody>
        </table>
      )}
    </section>
  )
}
