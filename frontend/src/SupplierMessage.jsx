import React, { useState } from 'react'

const LANGUAGES = [['en', 'English'], ['bn', 'বাংলা']]

// The server writes the text; the person can change it before copying. Nothing is sent from here.
export default function SupplierMessage({ message }) {
  const [lang, setLang] = useState('en')
  const [edited, setEdited] = useState({})
  const [note, setNote] = useState('')
  const text = edited[lang] ?? message[lang]

  async function copy() {
    try { await navigator.clipboard.writeText(text); setNote('Copied.') }
    catch { setNote('Could not copy. Select the text and copy it yourself.') }
  }

  return (
    <details className="supplier-message">
      <summary>Ask the supplier to fix it</summary>
      <div className="segments" role="group" aria-label="Message language">
        {LANGUAGES.map(([code, label]) => (
          <button key={code} type="button" lang={code} aria-pressed={lang === code}
                  onClick={() => { setLang(code); setNote('') }}>{label}</button>
        ))}
      </div>
      <textarea lang={lang} aria-label="Message to the supplier" rows={text.split('\n').reduce((n, line) => n + Math.max(1, Math.ceil(line.length / 34)), 0)} value={text}
                onChange={(e) => { setEdited({ ...edited, [lang]: e.target.value }); setNote('') }} />
      <p className="hint">Compare the values with the paper challan before you send this.</p>
      <button type="button" className="btn" onClick={copy}>Copy message</button>
      <span className="saved" role="status">{note}</span>
    </details>
  )
}
