// The text that was read from the file, with the selected value marked like a highlighter pen.
import React, { useEffect, useRef, useState } from 'react'
import { Loading } from './ui.jsx'

const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

// Ways the value might be written on the page: as extracted, with thousands separators, and the model's evidence.
function candidates(focus) {
  const out = []
  const value = String(focus.value ?? '').trim()
  if (value) {
    out.push(value)
    if (/^-?\d+(\.\d+)?$/.test(value)) {
      const n = Number(value)
      out.push(n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 }), n.toFixed(2), String(n))
    }
  }
  if (focus.evidence) out.push(String(focus.evidence).trim())
  return out.filter((c) => c.length > 1)
}

function find(text, focus) {
  for (const c of candidates(focus)) {
    // Spaces may differ between the page and the value; digits must not match inside a longer number.
    const body = c.split(/\s+/).map(escape).join('\\s+')
    const re = new RegExp((/^\d/.test(c) ? '(?<![\\d.,])' : '') + body + (/\d$/.test(c) ? '(?![\\d]|[.,]\\d)' : ''), 'i')
    const m = re.exec(text || '')
    if (m) return [m.index, m.index + m[0].length]
  }
  return null
}

const pageName = (p) => (p.label ? `Sheet ${p.label}` : `Page ${p.page_number}`)

export default function SourcePanel({ pages, focus, onLoad }) {
  const [index, setIndex] = useState(0)
  const box = useRef()
  const mark = useRef()

  // When a field is selected, jump to the page of that invoice which contains it.
  useEffect(() => {
    if (!focus || !pages) return
    const inRange = (p) => p.page_number >= (focus.start || 1) && p.page_number <= (focus.end || Infinity)
    let i = pages.findIndex((p) => inRange(p) && find(p.text, focus))
    if (i < 0) i = pages.findIndex(inRange)
    if (i >= 0) setIndex(i)
  }, [focus, pages])

  const page = pages?.[Math.min(index, pages.length - 1)]
  const onThisInvoice = page && focus && page.page_number >= (focus.start || 1) && page.page_number <= (focus.end || Infinity)
  const hit = onThisInvoice ? find(page.text, focus) : null

  // Scroll inside the panel only, so the form does not jump.
  useEffect(() => {
    if (mark.current && box.current) box.current.scrollTop = mark.current.offsetTop - box.current.clientHeight / 3
  }, [focus, page])

  return (
    <aside className="source sheet" aria-label="Document text">
      <div className="source-head">
        <h2>What was read</h2>
        {pages?.length > 1 && (
          <select value={index} onChange={(e) => setIndex(Number(e.target.value))} aria-label="Page">
            {pages.map((p, i) => <option key={p.page_number} value={i}>{pageName(p)}</option>)}
          </select>
        )}
      </div>
      {!pages ? (
        onLoad ? <div className="pad"><button className="btn" onClick={onLoad}>Show the document text</button></div> : <Loading />
      ) : !page ? <p className="hint pad">No text was read.</p> : (
        <>
          <p className={`source-hint ${focus && !hit ? 'miss' : ''}`} aria-live="polite">
            {!focus ? 'Click any value in the form to see where it appears.'
              : hit ? `${focus.label}: highlighted below.`
              : `${focus.label}: not found word for word on this page.`}
          </p>
          <pre ref={box}>
            {hit ? <>{page.text.slice(0, hit[0])}<mark ref={mark}>{page.text.slice(hit[0], hit[1])}</mark>{page.text.slice(hit[1])}</>
              : (page.text || '(empty page)')}
          </pre>
          <p className="source-meta">
            {pageName(page)}
            {page.method === 'ocr' ? ', read from a scan' : page.method === 'spreadsheet' ? ', from a spreadsheet' : ', digital text'}
            {page.ocr_confidence != null ? ` (scan quality ${Math.round(page.ocr_confidence)}%)` : ''}
          </p>
        </>
      )}
    </aside>
  )
}
