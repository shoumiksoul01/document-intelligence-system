import React, { useCallback, useEffect, useRef, useState } from 'react'
import { getToken, getEmail, clearSession, login, signup, getStats, MOCK } from './api.js'
import Documents from './Documents.jsx'
import DocumentDetail from './DocumentDetail.jsx'
import ReviewQueue from './ReviewQueue.jsx'
import Search from './Search.jsx'
import Business from './Business.jsx'
import Summary from './Summary.jsx'
import Privacy from './Privacy.jsx'
import { Icon, Notice, friendly } from './ui.jsx'

const NAV = [
  ['documents', 'Documents', 'files'],
  ['review', 'To check', 'check'],
  ['vat', 'VAT summary', 'sum'],
  ['search', 'Search', 'search'],
  ['business', 'My business', 'business'],
]

// The address bar holds the current screen (#/documents/12) so Back and Refresh work.
function parse(hash) {
  const [, page, id] = hash.split('/')
  if (page === 'privacy') return { page, docId: null }          // readable signed in or out
  return { page: NAV.some(([p]) => p === page) ? page : 'documents', docId: Number(id) || null }
}

function AuthScreen({ onDone }) {
  const [mode, setMode] = useState('signin')            // 'signin' | 'signup'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const creating = mode === 'signup'

  function switchMode(m) { setMode(m); setError('') }

  async function submit(e) {
    e.preventDefault()
    if (!email.trim() || !password) { setError('Type your email and password first.'); return }
    if (creating && password.length < 8) { setError('Use at least 8 characters for the password.'); return }
    setBusy(true); setError('')
    try { onDone(await (creating ? signup : login)(email.trim(), password)) }
    catch (err) { setError(friendly(err)) }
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
        <div className="segments mode" role="group" aria-label="Account">
          <button type="button" aria-pressed={!creating} onClick={() => switchMode('signin')}>Sign in</button>
          <button type="button" aria-pressed={creating} onClick={() => switchMode('signup')}>Create account</button>
        </div>
        <h2>{creating ? 'Create your account' : 'Welcome back'}</h2>
        <label className="field">
          <span>Email</span>
          <input type="email" value={email} autoFocus autoComplete="email" onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="field">
          <span>Password</span>
          <input type="password" value={password} autoComplete={creating ? 'new-password' : 'current-password'}
                 onChange={(e) => setPassword(e.target.value)} />
        </label>
        <p className="hint">{MOCK
          ? 'This is the demo. Any email and password works.'
          : creating ? 'At least 8 characters. Your documents are private to your account.' : 'Use the email and password you signed up with.'}</p>
        {error && <Notice>{error}</Notice>}
        <button className="btn primary wide" disabled={busy}>
          {busy ? 'Please wait…' : creating ? 'Create account' : 'Sign in'}
        </button>
        <p className="hint"><a href="#/privacy">Privacy: what happens to your documents</a></p>
      </form>
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState(getToken() ? getEmail() : '')     // signed-in email, or '' when signed out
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
    const onExpired = () => { dirty.current.clear(); setUser('') }      // the server no longer accepts the saved session
    window.addEventListener('hashchange', onHash)
    window.addEventListener('beforeunload', onUnload)
    window.addEventListener('session-expired', onExpired)
    return () => {
      window.removeEventListener('hashchange', onHash)
      window.removeEventListener('beforeunload', onUnload)
      window.removeEventListener('session-expired', onExpired)
    }
  }, [])

  const refreshStats = useCallback(() => setVersion((v) => v + 1), [])
  useEffect(() => {
    if (!user) return
    const load = () => getStats().then((s) => setNeedReview(s.invoices_needing_review ?? 0)).catch(() => {})
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [user, route, version])

  const setDirty = useCallback((id, isDirty) => {
    if (isDirty) dirty.current.add(id); else dirty.current.delete(id)
  }, [])

  if (!user && route.page === 'privacy') return <main className="page"><Privacy backLabel="Back to sign in" /></main>
  if (!user) return <AuthScreen onDone={(u) => setUser(u.email)} />

  const go = (page, id) => { window.location.hash = id ? `/${page}/${id}` : `/${page}` }
  const openDoc = (id) => go(route.page, id)

  function signOut() {
    if (dirty.current.size && !window.confirm('You have unsaved changes. Sign out anyway?')) return
    dirty.current.clear()
    clearSession()
    window.location.hash = ''
    setUser('')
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
        <div className="who" title={user}>{user}</div>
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
            : route.page === 'vat' ? <Summary onOpenDoc={openDoc} />
            : route.page === 'business' ? <Business />
            : route.page === 'privacy' ? <Privacy backLabel="Back to your documents" />
            : <Documents onOpen={openDoc} />}
        </div>
      </main>
    </div>
  )
}
