import React, { useEffect, useState } from 'react'
import { clearSession, deleteAccount, downloadPurchaseRows, getProfile, saveProfile } from './api.js'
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

function DeleteAccount() {
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(e) {
    e.preventDefault()
    if (!password) { setError('Type your password first.'); return }
    if (!window.confirm('Delete your account and all your documents? This cannot be undone.')) return
    setBusy(true); setError('')
    try {
      await deleteAccount(password)
      clearSession()
      window.location.hash = ''
      window.dispatchEvent(new Event('session-expired'))
    } catch (err) { setError(friendly(err)); setBusy(false) }
  }

  return (
    <form className="sheet business" onSubmit={submit} aria-labelledby="delete-title">
      <h2 id="delete-title">Delete your account</h2>
      <p className="hint">Removes your account, your files and everything read from them. Download anything you need first.</p>
      <label className="field">
        <span>Your password</span>
        <input type="password" value={password} autoComplete="current-password" onChange={(e) => setPassword(e.target.value)} />
      </label>
      {error && <Notice>{error}</Notice>}
      <div className="business-actions">
        <button className="btn danger" disabled={busy}>{busy ? 'Deleting…' : 'Delete account'}</button>
      </div>
    </form>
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
      <DeleteAccount />
      <p><a href="#/privacy">Privacy: what is stored and where</a></p>
    </>
  )
}
