import React, { useEffect, useState } from 'react'
import { getVatSummary, downloadPurchaseRows } from './api.js'
import { Empty, Icon, Loading, Notice, VAT_LABELS, VatBadge, friendly, longDate, money } from './ui.jsx'

const monthName = (m) => new Date(`${m}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })
const invoices = (n) => `${n} invoice${n === 1 ? '' : 's'}`

export default function Summary({ onOpenDoc }) {
  const [month, setMonth] = useState('')
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let alive = true
    setData(null); setError('')
    getVatSummary(month).then((d) => { if (alive) setData(d) }).catch((e) => { if (alive) setError(friendly(e)) })
    return () => { alive = false }
  }, [month])

  async function download() {
    setBusy(true); setError('')
    try { await downloadPurchaseRows(month) }
    catch (e) { setError(friendly(e)) }
    finally { setBusy(false) }
  }

  const count = data ? Object.values(data.totals).reduce((n, t) => n + t.count, 0) : 0

  return (
    <>
      <header className="page-head split">
        <div>
          <h1>VAT summary</h1>
          <p>VAT on your Mushak 6.3 purchase invoices. This is not tax advice.</p>
        </div>
        <div className="summary-actions">
          <select aria-label="Invoice month" value={month} onChange={(e) => setMonth(e.target.value)}>
            <option value="">All months</option>
            {[...new Set([...(data?.months || []), month].filter(Boolean))].map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
          </select>
          <button className="btn primary" disabled={busy || !count} onClick={download}>{busy ? 'Preparing…' : 'Download Excel'}</button>
        </div>
      </header>
      {error && <Notice>{error}</Notice>}
      {!data ? (!error && <Loading />) : count === 0 ? (
        <section className="sheet"><Empty title="No VAT invoices">Upload a Mushak 6.3 and it will be counted here.</Empty></section>
      ) : (
        <>
          <dl className="totals">
            {Object.entries(VAT_LABELS).map(([status, label]) => (
              <div key={status} className={`sheet total ${status}`}>
                <dt>{label}</dt>
                <dd><strong>{money(data.totals[status].vat, 'BDT')}</strong><small>{invoices(data.totals[status].count)}</small></dd>
              </div>
            ))}
          </dl>
          {data.without_amount > 0 && (
            <p className="hint">{invoices(data.without_amount)} with no VAT amount in taka {data.without_amount === 1 ? 'is' : 'are'} counted but not added.</p>
          )}

          {data.deadlines.length > 0 && (
            <section className="sheet">
              <h2 className="sheet-title">Claim deadlines</h2>
              <ul className="rows">
                {data.deadlines.map((d) => (
                  <li key={d.claim_by} className="due">
                    <span>By <strong>{longDate(d.claim_by)}</strong> <small>{invoices(d.count)}, safe or still to check</small></span>
                    <span className="amount">{money(d.vat, 'BDT')}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="sheet">
            <h2 className="sheet-title">Needs your attention</h2>
            {data.attention.length === 0 ? <Empty title="Nothing to fix">Every invoice here passed the checks.</Empty> : (
              <ul className="rows">
                {data.attention.map((r) => (
                  <li key={r.id}>
                    <button className="row attention-row" onClick={() => onOpenDoc(r.document_id)}>
                      <span className="row-main">
                        <strong>{r.supplier_name || 'Supplier not found'}</strong>
                        <small>{r.invoice_number || 'No invoice number'}{r.invoice_date ? `, dated ${longDate(r.invoice_date)}` : ''}</small>
                        <span className="why">{r.reason}{r.more_reasons > 0 && ` (+${r.more_reasons} more)`}</span>
                      </span>
                      <VatBadge status={r.status} />
                      <span className="amount">{money(r.vat, r.currency)}</span>
                      <Icon name="next" size={16} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </>
  )
}
