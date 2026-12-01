import React, { useCallback, useEffect, useRef, useState } from 'react'
import { listDocuments, uploadFiles, reprocessFailed } from './api.js'

export const STATUS_LABEL = {
  queued: 'Queued', processing: 'Processing', done: 'Done', needs_review: 'Needs review', failed: 'Failed',
}

export function StatusChip({ status }) {
  return <span className={`chip chip-${status}`}>{STATUS_LABEL[status] || status}</span>
}

export default function Documents({ onOpen }) {
  const [docs, setDocs] = useState([])
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const input = useRef()

  const load = useCallback(() => listDocuments().then(setDocs).catch((e) => setError(e.message)), [])

  useEffect(() => { load() }, [load])
  // Poll while anything is still running so progress bars move.
  const active = docs.some((d) => d.status === 'queued' || d.status === 'processing')
  useEffect(() => {
    if (!active) return
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [active, load])

  async function send(fileList) {
    const files = Array.from(fileList || [])
    if (!files.length) return
    setBusy(true); setError(''); setMessage('')
    try {
      const r = await uploadFiles(files)
      const dups = r.accepted.filter((a) => a.duplicate_of_document).length
      setMessage(`${r.accepted.length} file(s) queued` +
        (r.rejected.length ? `, ${r.rejected.length} rejected: ${r.rejected.map((x) => `${x.filename} (${x.error})`).join('; ')}` : '') +
        (dups ? `. ${dups} look like files uploaded before.` : ''))
      await load()
    } catch (e) { setError(e.message) }
    finally { setBusy(false); if (input.current) input.current.value = '' }
  }

  const failed = docs.filter((d) => d.status === 'failed').length

  return (
    <section>
      <div
        className={`drop ${drag ? 'drag' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files) }}
      >
        <p><strong>Drop files here</strong> or</p>
        <button disabled={busy} onClick={() => input.current.click()}>{busy ? 'Uploading…' : 'Choose files'}</button>
        <input ref={input} type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
               onChange={(e) => send(e.target.files)} />
        <p className="muted">PDF, JPG, PNG, TIFF, XLSX, XLS, CSV</p>
      </div>
      {message && <p className="ok">{message}</p>}
      {error && <p className="error">{error}</p>}

      <div className="row-between">
        <h2>Uploaded documents</h2>
        {failed > 0 && <button onClick={() => reprocessFailed().then(load).catch((e) => setError(e.message))}>Retry {failed} failed</button>}
      </div>
      <table>
        <thead><tr><th>#</th><th>File</th><th>Type</th><th>Status</th><th>Progress</th><th>Uploaded</th></tr></thead>
        <tbody>
          {docs.map((d) => {
            const pct = d.page_count ? Math.round((d.pages_done / d.page_count) * 100) : (d.status === 'done' || d.status === 'needs_review' ? 100 : 0)
            return (
              <tr key={d.id} className="click" onClick={() => onOpen(d.id)}>
                <td>{d.id}</td>
                <td>{d.original_name}</td>
                <td>{d.file_type}</td>
                <td><StatusChip status={d.status} /></td>
                <td>
                  <div className="bar"><div style={{ width: `${pct}%` }} /></div>
                  <small>{d.page_count ? `${d.pages_done}/${d.page_count} pages` : ''}</small>
                </td>
                <td>{new Date(d.created_at).toLocaleString()}</td>
              </tr>
            )
          })}
          {!docs.length && <tr><td colSpan="6" className="muted">No documents yet.</td></tr>}
        </tbody>
      </table>
    </section>
  )
}
