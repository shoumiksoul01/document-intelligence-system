import React, { useCallback, useEffect, useState } from 'react'
import { getDocument, getDocInvoices, getPages, reprocess } from './api.js'
import { StatusChip } from './Documents.jsx'
import InvoiceEditor from './InvoiceEditor.jsx'

export default function DocumentDetail({ id, onBack }) {
  const [doc, setDoc] = useState(null)
  const [invoices, setInvoices] = useState([])
  const [pages, setPages] = useState([])
  const [showText, setShowText] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const d = await getDocument(id)
      setDoc(d)
      if (d.status !== 'queued' && d.status !== 'processing') {
        setInvoices(await getDocInvoices(id))
      }
    } catch (e) { setError(e.message) }
  }, [id])

  useEffect(() => { load() }, [load])
  const running = doc && (doc.status === 'queued' || doc.status === 'processing')
  useEffect(() => {
    if (!running) return
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [running, load])

  useEffect(() => {
    if (showText && !pages.length) getPages(id).then(setPages).catch((e) => setError(e.message))
  }, [showText, id, pages.length])

  if (error) return <p className="error">{error} <button onClick={onBack}>Back</button></p>
  if (!doc) return <p>Loading…</p>

  return (
    <section>
      <button className="link" onClick={onBack}>← All documents</button>
      <div className="row-between">
        <h2>{doc.original_name} <StatusChip status={doc.status} /></h2>
        {!running && <button onClick={() => reprocess(id).then(load).catch((e) => setError(e.message))}>Reprocess</button>}
      </div>
      {doc.error_message && <p className="error">Error: {doc.error_message}</p>}
      {running && (
        <div>
          <div className="bar big"><div style={{ width: `${Math.round(doc.progress * 100)}%` }} /></div>
          <small>{doc.pages_done}/{doc.page_count || '?'} pages</small>
        </div>
      )}

      {invoices.length === 0 && !running && doc.status !== 'failed' && <p className="muted">No invoice was found in this document.</p>}
      {invoices.map((inv) => <InvoiceEditor key={inv.id} invoice={inv} onChanged={load} />)}

      <h3>Processing history</h3>
      <table className="small">
        <thead><tr><th>Stage</th><th>Result</th><th>Time</th><th>Detail</th></tr></thead>
        <tbody>
          {doc.events.map((e) => (
            <tr key={e.id}>
              <td>{e.stage}</td><td className={e.status === 'failed' ? 'error' : ''}>{e.status}</td>
              <td>{e.duration_ms != null ? `${(e.duration_ms / 1000).toFixed(1)} s` : ''}</td><td>{e.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3><button className="link" onClick={() => setShowText(!showText)}>{showText ? '▾' : '▸'} Extracted text</button></h3>
      {showText && pages.map((p) => (
        <details key={p.page_number}>
          <summary>{p.label ? `Sheet ${p.label}` : `Page ${p.page_number}`} · {p.method}{p.ocr_confidence != null ? ` · confidence ${p.ocr_confidence}` : ''}</summary>
          <pre>{p.text || '(empty)'}</pre>
        </details>
      ))}
    </section>
  )
}
