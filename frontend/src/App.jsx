import React, { useCallback, useEffect, useRef, useState } from 'react'
import { getKey, setKey, getStats, MOCK } from './api.js'
import Documents from './Documents.jsx'
import DocumentDetail from './DocumentDetail.jsx'
import ReviewQueue from './ReviewQueue.jsx'
import Search from './Search.jsx'
import { Icon, Notice, friendly } from './ui.jsx'

const NAV = [
  ['documents', 'Documents', 'files'],
  ['review', 'To check', 'check'],
  ['search', 'Search', 'search'],
]

// The address bar holds the current screen (#/documents/12) so Back and Refresh work.
function parse(hash) {
  const [, page, id] = hash.split('/')
  return { page: NAV.some(([p]) => p === page) ? page : 'documents', docId: Number(id) || null }
}

function SignIn({ onDone }) {
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    const key = value.trim()
    if (!key) { setError('Type the access key first.'); return }
    setBusy(true); setError('')
    setKey(key)
    try { await getStats(); onDone(key) }
    catch (err) { setKey(''); setError(friendly(err)) }
    finally { setBusy(false) }
  }

  return (
    <div className="signin">
      <div className="signin-intro">
        <div className="brand"><span className="brand-mark" />Document Intelligence</div>
        <h1>Invoices in, <br />checked data out.</h1>
        <ol className="steps">
          <li><strong>Add your files</strong><span>PDF, photos, scans or spreadsheets.</span></li>
          <li><strong>Check what is flagged</strong><span>See where each value came from and fix it.</span></li>
          <li><strong>Find it later</strong><span>Search by supplier, date, amount or meaning.</span></li>
        </ol>
      </div>
      <form className="signin-form" onSubmit={submit}>
        <h2>Sign in</h2>
        <label className="field">
          <span>Access key</span>
          <input type="password" value={value} autoFocus autoComplete="current-password"
                 onChange={(e) => setValue(e.target.value)} />
        </label>
        <p className="hint">{MOCK
          ? 'This is the demo. Any text works.'
          : <>This is the <code>API_KEY</code> value in the <code>.env</code> file of this installation.</>}</p>
        {error && <Notice>{error}</Notice>}
        <button className="btn primary wide" disabled={busy}>{busy ? 'Checking…' : 'Sign in'}</button>
      </form>
    </div>
  )
}

export default function App() {
  const [apiKey, setApiKey] = useState(getKey())
  const [route, setRoute] = useState(parse(window.location.hash))
  const [needReview, setNeedReview] = useState(0)
  const [version, setVersion] = useState(0)
  const dirty = useRef(new Set())      // ids of invoices with unsaved edits
  const current = useRef(window.location.hash)

  useEffect(() => {
    const onHash = () => {
      if (window.location.hash === current.current) return
      if (dirty.current.size && !window.confirm('You have unsaved changes. Leave without saving?')) {
        window.location.hash = current.current
        return
      }
      dirty.current.clear()
      current.current = window.location.hash
      setRoute(parse(window.location.hash))
      window.scrollTo(0, 0)
    }
    const onUnload = (e) => { if (dirty.current.size) { e.preventDefault(); e.returnValue = '' } }
    window.addEventListener('hashchange', onHash)
    window.addEventListener('beforeunload', onUnload)
    return () => { window.removeEventListener('hashchange', onHash); window.removeEventListener('beforeunload', onUnload) }
  }, [])

  const refreshStats = useCallback(() => setVersion((v) => v + 1), [])
  useEffect(() => {
    if (!apiKey) return
    const load = () => getStats().then((s) => setNeedReview(s.invoices_needing_review ?? 0)).catch(() => {})
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [apiKey, route, version])

  const setDirty = useCallback((id, isDirty) => {
    if (isDirty) dirty.current.add(id); else dirty.current.delete(id)
  }, [])

  if (!apiKey) return <SignIn onDone={setApiKey} />

  const go = (page, id) => { window.location.hash = id ? `/${page}/${id}` : `/${page}` }
  const openDoc = (id) => go(route.page, id)

  function signOut() {
    if (dirty.current.size && !window.confirm('You have unsaved changes. Sign out anyway?')) return
    dirty.current.clear()
    sessionStorage.removeItem('apiKey')
    setApiKey('')
  }

  return (
    <div className="shell">
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById('main').focus() }}>Skip to content</a>
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark" /><span>Document Intelligence</span></div>
        <nav aria-label="Main">
          {NAV.map(([id, label, icon]) => (
            <button key={id} className="nav-item" aria-current={route.page === id ? 'page' : undefined} onClick={() => go(id)}>
              <Icon name={icon} /><span>{label}</span>
              {id === 'review' && needReview > 0 && <b className="count" aria-label={`${needReview} invoices`}>{needReview}</b>}
            </button>
          ))}
        </nav>
        <button className="nav-item signout" onClick={signOut}><Icon name="exit" /><span>Sign out</span></button>
      </aside>
      <main id="main" tabIndex={-1}>
        {MOCK && <div className="demo-banner">Demo mode: sample data only, nothing is sent anywhere. Changes reset when you reload.</div>}
        <div className="page">
          {route.docId
            ? <DocumentDetail key={route.docId} id={route.docId} backLabel={NAV.find(([p]) => p === route.page)[1]}
                              onBack={() => go(route.page)} onOpenDoc={openDoc} setDirty={setDirty} onChanged={refreshStats} />
            : route.page === 'review' ? <ReviewQueue onOpenDoc={openDoc} />
            : route.page === 'search' ? <Search onOpenDoc={openDoc} />
            : <Documents onOpen={openDoc} />}
        </div>
      </main>
    </div>
  )
}
