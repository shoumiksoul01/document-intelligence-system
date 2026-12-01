import React, { useEffect, useState } from 'react'
import { getKey, setKey, getStats, MOCK } from './api.js'
import Documents from './Documents.jsx'
import DocumentDetail from './DocumentDetail.jsx'
import ReviewQueue from './ReviewQueue.jsx'
import Search from './Search.jsx'

const TABS = [
  ['documents', 'Documents'],
  ['review', 'Review queue'],
  ['search', 'Search'],
]

export default function App() {
  const [apiKey, setApiKey] = useState(getKey())
  const [tab, setTab] = useState('documents')
  const [openDoc, setOpenDoc] = useState(null)
  const [stats, setStats] = useState(null)

  useEffect(() => {
    if (!apiKey) return
    getStats().then(setStats).catch(() => setStats(null))
  }, [apiKey, tab, openDoc])

  if (!apiKey) {
    return (
      <div className="center-card">
        <h1>Document Intelligence</h1>
        <p>Enter the API key from your <code>.env</code> file.</p>
        <form onSubmit={(e) => { e.preventDefault(); const v = e.target.key.value.trim(); if (v) { setKey(v); setApiKey(v) } }}>
          <input name="key" type="password" placeholder="API key" autoFocus />
          <button>Continue</button>
        </form>
      </div>
    )
  }

  const goDoc = (id) => { setOpenDoc(id); setTab('documents') }
  const needReview = stats?.invoices_needing_review ?? 0

  return (
    <div className="app">
      {MOCK && <div className="demo-banner">Demo mode: sample data only, nothing is sent anywhere. Changes reset when you reload.</div>}
      <header>
        <h1>Document Intelligence</h1>
        <nav>
          {TABS.map(([id, label]) => (
            <button key={id} className={tab === id ? 'active' : ''} onClick={() => { setTab(id); setOpenDoc(null) }}>
              {label}{id === 'review' && needReview > 0 ? <span className="badge">{needReview}</span> : null}
            </button>
          ))}
        </nav>
        <button className="link" onClick={() => { sessionStorage.removeItem('apiKey'); setApiKey('') }}>Change key</button>
      </header>
      <main>
        {tab === 'documents' && (openDoc
          ? <DocumentDetail id={openDoc} onBack={() => setOpenDoc(null)} />
          : <Documents onOpen={goDoc} />)}
        {tab === 'review' && <ReviewQueue onOpenDoc={goDoc} />}
        {tab === 'search' && <Search onOpenDoc={goDoc} />}
      </main>
    </div>
  )
}
