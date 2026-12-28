import React, { useEffect, useState } from 'react'
import { downloadPurchaseRows, getProfile, saveProfile } from './api.js'
import { Notice, formatBin, friendly } from './ui.jsx'

function PurchaseRows() {
  const [month, setMonth] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function download() {
    setBusy(true); setError('')
    try { await downloadPurchaseRows(month) }
    catch (e) { setError(friendly(e)) }
    finally { setBusy(false) }
  }

  return (
    <section className="sheet business" aria-labelledby="rows-title">
      <h2 id="rows-title">Purchase rows for Mushak 6.1</h2>
      <p className="hint">An Excel file of your Mushak 6.3 purchases to copy into your register. Invoices that are safe to claim are on one sheet, the rest on another with the reasons. This is not the official form.</p>
      <label className="field">
        <span>Month (empty for all)</span>
        <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
      </label>
      {error && <Notice>{error}</Notice>}
      <div className="business-actions">
        <button type="button" className="btn" disabled={busy} onClick={download}>{busy ? 'Making the file…' : 'Download Excel file'}</button>
      </div>
    </section>
  )
}

export default function Business() {
  const [form, setForm] = useState(null)        // null while loading
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    getProfile()
      .then((p) => setForm({ company_name: p.company_name || '', bin: formatBin(p.bin) }))
      .catch((e) => { setError(friendly(e)); setForm({ company_name: '', bin: '' }) })
  }, [])

  const change = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setSaved(false) }

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError(''); setSaved(false)
    try {
      const p = await saveProfile(form)
      setForm({ company_name: p.company_name, bin: formatBin(p.bin) }); setSaved(true)
    } catch (err) { setError(friendly(err)) }
    finally { setBusy(false) }
  }

  return (
    <>
      <header className="page-head">
        <h1>My business</h1>
        <p>Your purchase invoices are checked against these. VAT can only be claimed when the invoice carries your BIN.</p>
      </header>
      {form && (
        <form className="sheet business" onSubmit={submit}>
          <label className="field">
            <span>Business name</span>
            <input value={form.company_name} maxLength={200} onChange={change('company_name')} />
          </label>
          <label className="field">
            <span>Your BIN (13 digits)</span>
            <input value={form.bin} inputMode="numeric" placeholder="000000000-0000" onChange={change('bin')} />
          </label>
          {error && <Notice>{error}</Notice>}
          <div className="business-actions">
            <button className="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
            <span className="saved" role="status">{saved && 'Saved.'}</span>
          </div>
        </form>
      )}
      <PurchaseRows />
    </>
  )
}
