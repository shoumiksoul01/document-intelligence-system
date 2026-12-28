import React, { useCallback, useEffect, useRef, useState } from 'react'
import { getProfile, listDocuments, uploadFiles, reprocessFailed } from './api.js'
import { Empty, Icon, Loading, Notice, Status, friendly, isRunning, when } from './ui.jsx'

const FILTERS = [
  ['all', 'All files', () => true],
  ['running', 'In progress', isRunning],
  ['needs_review', 'Check needed', (d) => d.status === 'needs_review'],
  ['done', 'Ready', (d) => d.status === 'done'],
  ['failed', 'Failed', (d) => d.status === 'failed'],
]
const ACCEPT = '.pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv'

export default function Documents({ onOpen }) {
  const [docs, setDocs] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(0)
  const [drag, setDrag] = useState(false)
  const [filter, setFilter] = useState('all')
  const [name, setName] = useState('')
  const [noBin, setNoBin] = useState(false)
  const input = useRef()
  const depth = useRef(0)

  const load = useCallback(() => listDocuments()
    .then((d) => { setDocs(d); setLoadError('') })
    .catch((e) => setLoadError(friendly(e))), [])

  useEffect(() => { load() }, [load])
  useEffect(() => { getProfile().then((p) => setNoBin(!p.bin)).catch(() => {}) }, [])
  // Poll while anything is still running so progress bars move.
  const active = (docs || []).some(isRunning)
  useEffect(() => {
    if (!active && !loadError) return
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [active, loadError, load])

  const send = useCallback(async (fileList) => {
    const files = Array.from(fileList || [])
    if (!files.length) return
    setBusy(files.length); setActionError(''); setResult(null)
    try {
      setResult(await uploadFiles(files))
      setFilter('all'); setName('')
      await load()
    } catch (e) { setActionError(friendly(e)) }
    finally { setBusy(0); if (input.current) input.current.value = '' }
  }, [load])

  // Files can be dropped anywhere on this screen, not only on the box.
  useEffect(() => {
    const hasFiles = (e) => Array.from(e.dataTransfer?.types || []).includes('Files')
    const enter = (e) => { if (hasFiles(e)) { e.preventDefault(); depth.current += 1; setDrag(true) } }
    const over = (e) => { if (hasFiles(e)) e.preventDefault() }
    const leave = (e) => { if (hasFiles(e)) { depth.current -= 1; if (depth.current <= 0) setDrag(false) } }
    const drop = (e) => { if (hasFiles(e)) { e.preventDefault(); depth.current = 0; setDrag(false); send(e.dataTransfer.files) } }
    const events = { dragenter: enter, dragover: over, dragleave: leave, drop }
    Object.entries(events).forEach(([k, f]) => window.addEventListener(k, f))
    return () => Object.entries(events).forEach(([k, f]) => window.removeEventListener(k, f))
  }, [send])

  const all = docs || []
  const match = FILTERS.find(([id]) => id === filter)[2]
  const shown = all.filter((d) => match(d) && d.original_name.toLowerCase().includes(name.trim().toLowerCase()))
  const failed = all.filter((d) => d.status === 'failed').length
  const duplicates = result?.accepted.filter((a) => a.duplicate_of_document) || []

  return (
    <>
      <header className="page-head">
        <h1>Documents</h1>
        <p>Add invoices here. They are read and checked automatically.</p>
      </header>

      {noBin && (
        <p className="setup-hint">Checking VAT purchase invoices? <a href="#/business">Add your BIN</a> so each one can be compared with it.</p>
      )}

      <div className={`drop ${drag ? 'drag' : ''}`}>
        <span className="drop-icon"><Icon name="upload" size={26} /></span>
        <div className="drop-text">
          <strong>{drag ? 'Release to upload' : 'Drag files here'}</strong>
          <span>PDF, JPG, PNG, TIFF, XLSX, XLS or CSV. You can add several at once.</span>
        </div>
        <button className="btn primary" disabled={busy > 0} onClick={() => input.current.click()}>
          {busy ? `Uploading ${busy} file${busy > 1 ? 's' : ''}…` : 'Choose files'}
        </button>
        <input ref={input} type="file" multiple hidden accept={ACCEPT} onChange={(e) => send(e.target.files)} />
      </div>

      {result && result.accepted.length > 0 && (
        <Notice kind="success" onClose={() => setResult(null)}>
          {result.accepted.length === 1 ? '1 file uploaded.' : `${result.accepted.length} files uploaded.`} You can follow progress below.
          {duplicates.map((d) => (
            <div key={d.id}>{d.filename} looks the same as an earlier upload.{' '}
              <button className="text-btn" onClick={() => onOpen(d.duplicate_of_document)}>Open the earlier one</button></div>
          ))}
        </Notice>
      )}
      {result?.rejected.length > 0 && (
        <Notice onClose={() => setResult(null)}>
          {result.rejected.map((r, i) => <div key={i}><strong>{r.filename}</strong> was not uploaded: {r.error}</div>)}
        </Notice>
      )}
      {actionError && <Notice onClose={() => setActionError('')}>{actionError}</Notice>}
      {loadError && <Notice>{loadError}</Notice>}

      {docs === null ? (!loadError && <Loading label="Loading documents" />) : (
        <section className="sheet">
          <div className="toolbar">
            <div className="segments" role="group" aria-label="Show">
              {FILTERS.map(([id, label, test]) => (
                <button key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>
                  {label} <span>{all.filter(test).length}</span>
                </button>
              ))}
            </div>
            <input className="name-filter" type="search" placeholder="Find by file name" aria-label="Find by file name"
                   value={name} onChange={(e) => setName(e.target.value)} />
            {failed > 0 && (
              <button className="btn" onClick={() => reprocessFailed().then(load).catch((e) => setActionError(friendly(e)))}>
                <Icon name="retry" size={16} />Retry {failed} failed
              </button>
            )}
          </div>

          {shown.length === 0 ? (
            all.length === 0
              ? <Empty title="No documents yet">Upload your first invoice with the button above.</Empty>
              : <Empty title="No files match">Choose “All files” or clear the file name.</Empty>
          ) : (
            <ul className="rows">
              {shown.map((d) => {
                const pct = d.page_count ? Math.round((d.pages_done / d.page_count) * 100) : 0
                return (
                  <li key={d.id}>
                    <button className="row" onClick={() => onOpen(d.id)}>
                      <span className={`filetype filetype-${d.file_type}`}>{d.file_type === 'image' ? 'IMG' : d.file_type.toUpperCase()}</span>
                      <span className="row-main">
                        <strong>{d.original_name}</strong>
                        {isRunning(d) ? (
                          <span className="progress-line">
                            <span className="bar"><span style={{ width: `${pct}%` }} /></span>
                            {d.status === 'queued' ? 'Waiting to start'
                              : d.page_count ? (d.pages_done >= d.page_count ? 'Pulling out the invoice details'
                                : `Page ${d.pages_done} of ${d.page_count}`) : 'Starting'}
                          </span>
                        ) : (
                          <small className={d.status === 'failed' ? 'bad-text' : ''}>
                            {d.status === 'failed' ? (d.error_message || 'Could not be read')
                              : d.page_count ? `${d.page_count} page${d.page_count > 1 ? 's' : ''}` : ''}
                          </small>
                        )}
                      </span>
                      <Status status={d.status} />
                      <time dateTime={d.created_at}>{when(d.created_at)}</time>
                      <Icon name="next" size={16} />
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
          {all.length >= 200 && <p className="hint pad">Showing the latest 200 files.</p>}
        </section>
      )}
    </>
  )
}
