import React, { useCallback, useEffect, useState } from 'react'
import { getDocument, getDocInvoices, getPages, reprocess, searchInvoices, viewOriginal, deleteDocument } from './api.js'
import InvoiceEditor from './InvoiceEditor.jsx'
import SourcePanel from './SourcePanel.jsx'
import { Empty, Icon, Loading, Notice, Status, friendly, isRunning } from './ui.jsx'

const AUTO_LOAD_PAGES = 30   // longer documents load their text only when asked

const STAGES = {
  upload: 'File received', extract_text: 'Text read from file', ocr: 'Text read from scan (OCR)',
  llm_extract: 'Invoice details extracted', validate: 'Checks run', embed: 'Added to meaning search', reprocess: 'Started again',
}

export default function DocumentDetail({ id, backLabel, onBack, onOpenDoc, setDirty, onChanged }) {
  const [doc, setDoc] = useState(null)
  const [invoices, setInvoices] = useState(null)
  const [pages, setPages] = useState(null)
  const [wantText, setWantText] = useState(false)
  const [focus, setFocus] = useState(null)     // the field whose source should be highlighted
  const [others, setOthers] = useState([])     // other documents still waiting for a check
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const d = await getDocument(id)
      setDoc(d)
      setError('')
      if (!isRunning(d)) {
        const list = await getDocInvoices(id)
        setInvoices(list)
        const waiting = await searchInvoices({ status: 'needs_review', limit: 200 })
        setOthers(waiting.filter((w) => w.document_id !== id))
      } else {
        setInvoices(null); setPages(null)
      }
    } catch (e) { setError(friendly(e)) }
  }, [id])

  useEffect(() => { load() }, [load])
  const running = isRunning(doc)
  useEffect(() => {
    if (!running) return
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [running, load])

  const loadText = doc && !running && !pages && (wantText || (doc.page_count || 0) <= AUTO_LOAD_PAGES)
  useEffect(() => {
    if (loadText) getPages(id).then(setPages).catch((e) => setError(friendly(e)))
  }, [loadText, id])

  const changed = useCallback(async () => { await load(); onChanged() }, [load, onChanged])

  const back = <button className="text-btn back" onClick={onBack}><Icon name="back" size={16} />{backLabel}</button>

  if (!doc) return <>{back}{error ? <Notice>{error}</Notice> : <Loading label="Opening document" />}</>

  const toCheck = (invoices || []).filter((i) => i.review_status === 'needs_review').length
  const pct = Math.round((doc.progress || 0) * 100)

  return (
    <>
      {back}
      <header className="page-head split">
        <div>
          <h1 className="filename">{doc.original_name}</h1>
          <p>
            {invoices && invoices.length > 0
              ? `${invoices.length} invoice${invoices.length > 1 ? 's' : ''} found. ${toCheck ? `${toCheck} need${toCheck > 1 ? '' : 's'} your check.` : 'Nothing left to check.'}`
              : <Status status={doc.status} />}
          </p>
        </div>
        <div className="head-buttons">
        <button className="btn" onClick={() => viewOriginal(id, doc.original_name).catch((e) => setError(friendly(e)))}>Original file</button>
        {!running && (
          <button className="btn" onClick={() => {
            if (doc.status !== 'failed' && !window.confirm('Read this file again? Your corrections and payment answers for it will be lost.')) return
            reprocess(id).then(load).catch((e) => setError(friendly(e)))
          }}><Icon name="retry" size={16} />{doc.status === 'failed' ? 'Try again' : 'Read again'}</button>
        )}
        {doc.status !== 'processing' && (
          <button className="btn danger" onClick={() => {
            if (!window.confirm('Delete this document? The file, what was read from it and your corrections are removed for good.')) return
            deleteDocument(id).then(() => {
              (invoices || []).forEach((i) => setDirty(i.id, false))      // nothing left to save
              onChanged(); onBack()
            }).catch((e) => setError(friendly(e)))
          }}>Delete</button>
        )}
        </div>
      </header>

      {error && <Notice>{error}</Notice>}
      {doc.status === 'failed' && (
        <Notice>
          <strong>This file could not be processed.</strong>
          <div>{doc.error_message}</div>
          <div>Press “Try again”. If it fails again, upload a new copy of the file.</div>
        </Notice>
      )}

      {running && (
        <section className="sheet pad working">
          <strong>{doc.status === 'queued' ? 'Waiting to start' : 'Reading your document'}</strong>
          <div className="bar big" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${pct}%` }} /></div>
          <p>{doc.page_count ? `${doc.pages_done} of ${doc.page_count} pages read` : 'Counting pages'}. This screen updates by itself, and you can leave it.</p>
        </section>
      )}

      {!running && invoices && toCheck === 0 && others.length > 0 && (
        <div className="next-up">
          <span>{others.length} more invoice{others.length > 1 ? 's are' : ' is'} waiting for a check.</span>
          <button className="btn primary" onClick={() => onOpenDoc(others[0].document_id)}>Check the next one<Icon name="next" size={16} /></button>
        </div>
      )}

      {!running && !invoices && !error && <Loading />}

      {!running && invoices && (
        <div className="workbench">
          <div className="invoices">
            {invoices.length === 0 && doc.status !== 'failed' && (
              <section className="sheet"><Empty title="No invoice found">Check the document text to see what was read.</Empty></section>
            )}
            {invoices.map((inv) => (
              <InvoiceEditor key={inv.id} invoice={inv} onChanged={changed} setDirty={setDirty} onFocusField={setFocus} />
            ))}
          </div>
          {(doc.page_count || 0) > 0 && (
            <SourcePanel pages={pages} focus={focus} onLoad={loadText ? null : () => setWantText(true)} />
          )}
        </div>
      )}

      <details className="history">
        <summary>Processing history</summary>
        <ol>
          {doc.events.map((e) => (
            <li key={e.id} className={e.status === 'failed' ? 'failed' : ''}>
              <span>{STAGES[e.stage] || e.stage}{e.status === 'failed' ? ' (failed)' : ''}</span>
              <small>{e.detail}</small>
              <time>{e.duration_ms != null ? `${(e.duration_ms / 1000).toFixed(1)} s` : ''}</time>
            </li>
          ))}
        </ol>
      </details>
    </>
  )
}
