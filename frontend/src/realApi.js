const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'

// The session token lives in sessionStorage: it goes away when the tab closes and is never part of the site's files.
const TOKEN = 'docint.token'
const EMAIL = 'docint.email'
export const getToken = () => sessionStorage.getItem(TOKEN) || ''
export const getEmail = () => sessionStorage.getItem(EMAIL) || ''
const saveSession = ({ token, user }) => { sessionStorage.setItem(TOKEN, token); sessionStorage.setItem(EMAIL, user.email) }
export const clearSession = () => { sessionStorage.removeItem(TOKEN); sessionStorage.removeItem(EMAIL) }

async function send(path, opts = {}) {
  const token = getToken()
  const res = await fetch(BASE + path, {
    ...opts,
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(opts.headers || {}) },
  })
  if (!res.ok) {
    // A saved session that the server no longer accepts (expired): drop it so the sign-in screen appears.
    if (res.status === 401 && token && !path.startsWith('/auth/')) {
      clearSession()
      window.dispatchEvent(new Event('session-expired'))
    }
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail
        : j.detail?.rejected ? j.detail.rejected.map((x) => `${x.filename}: ${x.error}`).join('; ')
        : JSON.stringify(j.detail)
    } catch (_) { /* keep statusText */ }
    throw new Error(`${res.status}: ${msg}`)
  }
  return res
}
const req = (path, opts) => send(path, opts).then((res) => res.json())

const authPost = (path, email, password) =>
  req(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password }) })
    .then((s) => { saveSession(s); return s.user })
export const login = (email, password) => authPost('/auth/login', email, password)
export const signup = (email, password) => authPost('/auth/signup', email, password)

const qs = (params) => {
  const p = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => { if (v !== '' && v != null) p.set(k, v) })
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const uploadFiles = (files) => {
  const fd = new FormData()
  files.forEach((f) => fd.append('files', f))
  return req('/documents', { method: 'POST', body: fd })
}
export const listDocuments = (status) => req('/documents' + qs({ status, limit: 200 }))
export const getDocument = (id) => req(`/documents/${id}`)
export const getPages = (id) => req(`/documents/${id}/pages`)
export const getDocInvoices = (id) => req(`/documents/${id}/invoices`)
export const reprocess = (id) => req(`/documents/${id}/reprocess`, { method: 'POST' })
export const reprocessFailed = () => req('/documents/reprocess-failed', { method: 'POST' })
export const searchInvoices = (params) => req('/invoices' + qs(params))
export const getInvoice = (id) => req(`/invoices/${id}`)
export const patchInvoice = (id, body) =>
  req(`/invoices/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const approveInvoice = (id) => req(`/invoices/${id}/approve`, { method: 'POST' })
export const semanticSearch = (q) => req('/search/semantic' + qs({ q }))
export const getVatSummary = (month) => req('/vat/summary' + qs({ month }))
export const answerPayment = (id, paid_by_bank) =>
  req(`/invoices/${id}/payment`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ paid_by_bank }) })
// Files need the sign-in header, so they are fetched first and then handed to the browser.
const save = (blob, name) => {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
export const downloadPurchaseRows = async (month) => {
  const blob = await (await send('/export/mushak61' + qs({ month }))).blob()
  save(blob, `mushak-6.1-purchase-rows-${month || 'all'}.xlsx`)
}
// PDFs and photos open in a new tab; the rest are saved. The tab is opened before the fetch, or it counts as a pop-up.
export const viewOriginal = async (id, name) => {
  const tab = /\.(pdf|png|jpe?g)$/i.test(name) ? window.open('', '_blank') : null
  try {
    const blob = await (await send(`/documents/${id}/file`)).blob()
    if (!tab) return save(blob, name)
    const url = URL.createObjectURL(blob)
    tab.location = url
    setTimeout(() => URL.revokeObjectURL(url), 60000)
  } catch (e) {
    tab?.close()
    throw e
  }
}
export const deleteDocument = (id) => send(`/documents/${id}`, { method: 'DELETE' })
export const deleteAccount = (password) =>
  send('/auth/delete-account', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) })
export const getStats = () => req('/stats')
export const getProfile = () => req('/profile')
export const saveProfile = (body) =>
  req('/profile', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
