import React, { useEffect, useState } from 'react'
import { getProfile, saveProfile } from './api.js'
import { Notice, formatBin, friendly } from './ui.jsx'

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
    </>
  )
}
