// In-memory demo data so the interface can be previewed without the backend.
const wait = (v) => new Promise((r) => setTimeout(() => r(JSON.parse(JSON.stringify(v))), 150))
const now = () => Date.now()
const iso = (ms) => new Date(ms).toISOString()

// Demo sign-in: any email and password works and nothing is sent anywhere.
export const getToken = () => sessionStorage.getItem('docint.token') || ''
export const getEmail = () => sessionStorage.getItem('docint.email') || ''
export const clearSession = () => { sessionStorage.removeItem('docint.token'); sessionStorage.removeItem('docint.email') }
const demoSession = (email) => {
  sessionStorage.setItem('docint.token', 'demo'); sessionStorage.setItem('docint.email', email)
  return wait({ id: 1, email })
}
export const login = (email) => demoSession(email)
export const signup = (email) => demoSession(email)

const docs = [
  { id: 1, original_name: 'acme_invoice_0042.pdf', file_type: 'pdf', status: 'done', page_count: 3, pages_done: 3, created_at: iso(now() - 3600e3) },
  { id: 2, original_name: 'scanned_receipt.jpg', file_type: 'image', status: 'needs_review', page_count: 1, pages_done: 1, created_at: iso(now() - 1800e3) },
  { id: 3, original_name: 'supplier_ledger.xlsx', file_type: 'xlsx', status: 'done', page_count: 2, pages_done: 2, created_at: iso(now() - 900e3) },
  { id: 4, original_name: 'corrupted_scan.pdf', file_type: 'pdf', status: 'failed', page_count: null, pages_done: 0, created_at: iso(now() - 600e3), error_message: 'Corrupted PDF: EOF marker not found' },
  { id: 5, original_name: 'year_end_batch_1000_pages.pdf', file_type: 'pdf', status: 'processing', page_count: 1000, pages_done: 0, created_at: iso(now()), _start: now(), _duration: 40000 },
]

const li = (position, description, quantity, unit_price, amount) => ({ position, description, quantity, unit_price, amount })
const invoices = [
  { id: 1, document_id: 1, start_page: 1, end_page: 3, invoice_number: 'INV-2026-0042', invoice_date: '2026-11-15', supplier_name: 'Acme Supplies Ltd',
    customer_name: 'Care Guide BD', subtotal: '125.00', tax: '12.50', total: '137.50', currency: 'USD', review_status: 'ok',
    confidence: { invoice_number: 0.98, invoice_date: 0.97, supplier_name: 0.95, customer_name: 0.93, subtotal: 0.99, tax: 0.99, total: 0.99, currency: 0.9 },
    source_snippets: { invoice_number: 'Invoice No: INV-2026-0042', total: 'Total: 137.50 USD' }, updated_at: iso(now()),
    line_items: [li(1, 'Nitrile exam gloves (box)', '2.0000', '50.0000', '100.00'), li(2, 'Hand sanitizer 500ml', '1.0000', '25.0000', '25.00')],
    validation_errors: [], corrections: [] },
  { id: 2, document_id: 2, start_page: 1, end_page: 1, invoice_number: 'SI001490', invoice_date: '2026-10-03', supplier_name: 'Dhaka Office Mart',
    customer_name: null, subtotal: '24893.44', tax: '1244.67', total: '26813.11', currency: 'BDT', review_status: 'needs_review',
    confidence: { invoice_number: 0.55, invoice_date: 0.9, supplier_name: 0.92, subtotal: 0.88, tax: 0.9, total: 0.4, currency: 0.8 },
    source_snippets: {}, updated_at: iso(now()),
    line_items: [li(1, 'Printer toner', '4.0000', '737.2900', '2949.16'), li(2, 'Meal catering', '12.0000', '767.7200', '9212.64'), li(3, 'Internet service', '7.0000', '766.3400', '5000.00')],
    validation_errors: [
      { rule: 'total_mismatch', severity: 'error', field: 'total', message: 'Subtotal 24893.44 + tax 1244.67 = 26138.11, but total is 26813.11' },
      { rule: 'line_item_mismatch', severity: 'error', field: 'line_items[3]', message: 'Line 3: 7.0000 x 766.3400 = 5364.38, but amount is 5000.00' },
      { rule: 'subtotal_mismatch', severity: 'error', field: 'subtotal', message: 'Line items add up to 17161.80, but subtotal is 24893.44' },
      { rule: 'missing_field', severity: 'warning', field: 'customer_name', message: "Field 'customer_name' is missing" },
      { rule: 'low_confidence', severity: 'warning', field: 'total', message: "Low confidence for 'total' (0.40)" },
    ], corrections: [] },
  { id: 3, document_id: 3, start_page: 1, end_page: 2, invoice_number: 'BD/2026/917', invoice_date: '2026-09-21', supplier_name: 'Padma Trading Co',
    customer_name: 'Cottage Home Care', subtotal: '8177.85', tax: '1226.68', total: '9404.53', currency: 'BDT', review_status: 'ok',
    confidence: { invoice_number: 0.96, total: 0.97 }, source_snippets: {}, updated_at: iso(now()),
    line_items: [li(1, 'Cleaning service (monthly)', '3.0000', '1500.0000', '4500.00'), li(2, 'Laundry service', '1.0000', '3677.8500', '3677.85')],
    validation_errors: [], corrections: [] },
  // A made-up Mushak 6.3, the Bangladesh VAT invoice.
  { id: 4, document_id: 3, start_page: 3, end_page: 3, invoice_number: '2026/7528', invoice_date: '2026-10-06', supplier_name: 'শাপলা ডেমো ট্রেডার্স',
    customer_name: 'সোনার তরী ডেমো এন্টারপ্রাইজ', subtotal: '12212.53', tax: '1831.88', total: '14044.41', currency: 'BDT', review_status: 'ok',
    is_mushak63: true, supplier_bin: '9994084960303', supplier_address: '৪৫ পরীক্ষা এভিনিউ, মতিঝিল, ঢাকা', customer_bin: '9990001110101',
    customer_address: '১২ নমুনা সড়ক, তেজগাঁও, ঢাকা', sd_amount: '0.00', vat_rate: '15.00',
    confidence: {}, source_snippets: {}, updated_at: iso(now()),
    line_items: [li(1, 'প্যাকিং কার্টন', '7.0000', '465.9700', '3261.79'), li(2, 'বৈদ্যুতিক তার', '4.0000', '1020.7200', '4082.88'), li(3, 'প্রিন্টার টোনার', '6.0000', '811.3100', '4867.86')],
    validation_errors: [], corrections: [] },
  { id: 5, document_id: 3, start_page: 4, end_page: 4, invoice_number: '2026/7531', invoice_date: '2026-11-18', supplier_name: 'Padmaful Test Supplies',
    customer_name: 'Shonar Tori Demo Enterprise', subtotal: '120000.00', tax: '18000.00', total: '138000.00', currency: 'BDT', review_status: 'ok',
    is_mushak63: true, supplier_bin: '9995550000202', supplier_address: '88 Demo Street, Agrabad, Chattogram', customer_bin: '9990001110101',
    customer_address: '12 Sample Road, Tejgaon, Dhaka', sd_amount: '0.00', vat_rate: '15.00', paid_by_bank: null,
    confidence: {}, source_snippets: {}, updated_at: iso(now()),
    line_items: [li(1, 'Office chair', '20.0000', '6000.0000', '120000.00')],
    validation_errors: [], corrections: [] },
]
const eventsFor = (d) => {
  const ev = [{ id: 1, stage: 'upload', status: 'ok', duration_ms: null, detail: d.original_name }]
  if (d.status === 'failed') return [...ev, { id: 2, stage: 'extract_text', status: 'failed', duration_ms: null, detail: d.error_message }]
  if (d.status === 'processing' || d.status === 'queued') return ev
  return [...ev,
    { id: 2, stage: d.file_type === 'image' ? 'ocr' : 'extract_text', status: 'ok', duration_ms: d.file_type === 'image' ? 1100 : 240, detail: null },
    { id: 3, stage: 'llm_extract', status: 'ok', duration_ms: 2300, detail: '1 invoice(s)' },
    { id: 4, stage: 'validate', status: 'ok', duration_ms: 12, detail: null },
    { id: 5, stage: 'embed', status: 'ok', duration_ms: 480, detail: '6 chunk(s)' }]
}

function tick(d) {
  if (d._start && (d.status === 'processing' || d.status === 'queued')) {
    const p = Math.min(1, (now() - d._start) / d._duration)
    d.pages_done = Math.round(p * (d.page_count || 1))
    if (p >= 1) { d.status = 'done'; d._start = null }
    else d.status = 'processing'
  }
}
const docOut = (d) => { tick(d); const { _start, _duration, ...rest } = d; return rest }

export const listDocuments = (status) => wait([...docs].reverse().map(docOut).filter((d) => !status || d.status === status))
export const getDocument = (id) => {
  const d = docs.find((x) => x.id === Number(id))
  if (!d) return Promise.reject(new Error('404: Document not found'))
  const o = docOut(d)
  o.progress = o.page_count ? o.pages_done / o.page_count : o.status === 'done' ? 1 : 0
  o.events = eventsFor(o)
  return wait(o)
}
// Demo page text is built from the sample invoice, so highlighting a field works like the real thing.
const pageText = (i) => [
  'INVOICE', `Supplier: ${i.supplier_name}`, `Invoice No: ${i.invoice_number}`, `Date: ${i.invoice_date}`,
  i.customer_name ? `Bill to: ${i.customer_name}` : '', '', 'Description    Qty    Unit price    Amount',
  ...i.line_items.map((l) => `${l.description}    ${Number(l.quantity)}    ${Number(l.unit_price).toFixed(2)}    ${l.amount}`),
  '', `Subtotal: ${i.subtotal}`, `Tax: ${i.tax}`, `Total: ${i.total} ${i.currency}`,
].join('\n')
const pageSnapshot = new Map(invoices.map((i) => [i.document_id, pageText(i)]))   // edits must not rewrite the "scan"
export const getPages = (id) => wait([{ page_number: 1, label: null, method: Number(id) === 2 ? 'ocr' : 'text_layer',
  ocr_confidence: Number(id) === 2 ? 71.4 : null, text: pageSnapshot.get(Number(id)) || 'Sample text for a newly uploaded demo file.' }])
export const getDocInvoices = (id) => wait(invoices.filter((i) => i.document_id === Number(id)).map(withVat))
export const reprocess = (id) => {
  const d = docs.find((x) => x.id === Number(id))
  d.status = 'processing'; d.error_message = null; d.page_count = 4; d.pages_done = 0; d._start = now(); d._duration = 5000
  return wait({ id: d.id, status: 'queued' })
}
export const reprocessFailed = () => { docs.filter((d) => d.status === 'failed').forEach((d) => reprocess(d.id)); return wait({ queued: [] }) }

let nextId = 6
export const uploadFiles = (files) => {
  const accepted = []
  const rejected = []
  files.forEach((f) => {
    const ext = f.name.split('.').pop().toLowerCase()
    if (!['pdf', 'jpg', 'jpeg', 'png', 'tif', 'tiff', 'xlsx', 'xls', 'csv'].includes(ext)) { rejected.push({ filename: f.name, error: `Unsupported file extension: .${ext}` }); return }
    const d = { id: nextId++, original_name: f.name, file_type: ['jpg', 'jpeg', 'png', 'tif', 'tiff'].includes(ext) ? 'image' : ext, status: 'processing',
      page_count: 8, pages_done: 0, created_at: iso(now()), _start: now(), _duration: 8000 }
    docs.push(d); accepted.push({ id: d.id, filename: f.name, file_type: d.file_type, duplicate_of_document: null })
  })
  return wait({ accepted, rejected })
}

const pick = (i) => ({ id: i.id, document_id: i.document_id, invoice_number: i.invoice_number, invoice_date: i.invoice_date, supplier_name: i.supplier_name,
  customer_name: i.customer_name, total: i.total, currency: i.currency, review_status: i.review_status, vat: vatOf(i) })
// A much reduced stand-in for the server's VAT check, enough to show the screens in the demo.
const vatOf = (i) => {
  if (!i.is_mushak63) return null
  const reasons = []
  if (!profile.bin) reasons.push({ code: 'no_profile', level: 'check', field: null, message: 'Add your BIN under My business so the buyer can be confirmed.' })
  else if (profile.bin !== i.customer_bin) reasons.push({ code: 'buyer_bin_other', level: 'at_risk', field: 'customer_bin', message: 'The invoice is made out to a different BIN.' })
  if (Number(i.total) > 100000 && i.paid_by_bank == null) reasons.push({ code: 'payment_unknown', level: 'check', field: 'paid_by_bank', message: 'Above Tk 100,000: was it paid through a bank or mobile banking?' })
  if (Number(i.total) > 100000 && i.paid_by_bank === false) reasons.push({ code: 'paid_cash', level: 'at_risk', field: 'paid_by_bank', message: 'Above Tk 100,000 and not paid through a bank or mobile banking.' })
  const status = reasons.some((r) => r.level === 'at_risk') ? 'at_risk' : reasons.length ? 'check' : 'safe'
  const result = { status, reasons, claim_by: '2027-05-15', asks_payment: Number(i.total) > 100000 }
  if (i.review_status !== 'needs_review' && reasons.some((r) => r.code === 'buyer_bin_other')) {
    result.supplier_message = {
      en: `Hello,\nYour Mushak 6.3 challan ${i.invoice_number} has a different buyer BIN from ours.\nPlease send us a corrected Mushak 6.3. Thank you.`,
      bn: `আসসালামু আলাইকুম,\nআপনাদের মূসক-৬.৩ চালান নং ${i.invoice_number}-এ ক্রেতার BIN আমাদের BIN-এর সাথে মিলছে না।\nঅনুগ্রহ করে সংশোধিত মূসক-৬.৩ পাঠাবেন। ধন্যবাদ।`,
    }
  }
  return result
}
const withVat = (i) => ({ ...i, vat: vatOf(i) })
// The same sums as the server's summary, over the demo invoices.
export const getVatSummary = (month) => {
  const mushak = invoices.filter((i) => i.is_mushak63).map(withVat)
  const months = [...new Set(mushak.map((i) => i.invoice_date?.slice(0, 7)).filter(Boolean))].sort().reverse()
  const shown = mushak.filter((i) => !month || !i.invoice_date || i.invoice_date.startsWith(month))
  const totals = Object.fromEntries(['safe', 'check', 'at_risk'].map((s) => [s, { count: 0, vat: 0 }]))
  const due = {}
  shown.forEach((i) => {
    const amount = i.currency === 'BDT' ? Number(i.tax || 0) : 0
    totals[i.vat.status].count += 1
    totals[i.vat.status].vat += amount
    if (i.vat.status !== 'at_risk') {
      due[i.vat.claim_by] ??= { claim_by: i.vat.claim_by, count: 0, vat: 0 }
      due[i.vat.claim_by].count += 1
      due[i.vat.claim_by].vat += amount
    }
  })
  const attention = shown.filter((i) => i.vat.status !== 'safe').sort((a, b) => (a.vat.status !== 'at_risk') - (b.vat.status !== 'at_risk'))
    .map((i) => ({ id: i.id, document_id: i.document_id, supplier_name: i.supplier_name, invoice_number: i.invoice_number, invoice_date: i.invoice_date,
      currency: i.currency, vat: i.tax, status: i.vat.status, claim_by: i.vat.claim_by, reason: i.vat.reasons[0]?.message || '',
      more_reasons: Math.max(i.vat.reasons.length - 1, 0) }))
  return wait({ month: month || null, months, totals, without_amount: 0,
    deadlines: Object.values(due).sort((a, b) => a.claim_by.localeCompare(b.claim_by)), attention })
}
export const searchInvoices = (p = {}) => wait(invoices.filter((i) => {
  const q = (p.q || '').toLowerCase()
  if (q && ![i.invoice_number, i.supplier_name, i.customer_name].some((v) => (v || '').toLowerCase().includes(q))) return false
  if (p.supplier && !(i.supplier_name || '').toLowerCase().includes(p.supplier.toLowerCase())) return false
  if (p.status && i.review_status !== p.status) return false
  if (p.vat && vatOf(i)?.status !== p.vat) return false
  if (p.date_from && i.invoice_date < p.date_from) return false
  if (p.date_to && i.invoice_date > p.date_to) return false
  if (p.min_total && Number(i.total) < Number(p.min_total)) return false
  if (p.max_total && Number(i.total) > Number(p.max_total)) return false
  return true
}).map(pick))
export const getInvoice = (id) => wait(withVat(invoices.find((i) => i.id === Number(id))))

export const patchInvoice = (id, body) => {
  const inv = invoices.find((i) => i.id === Number(id))
  Object.entries(body).forEach(([k, v]) => {
    if (k === 'line_items') {
      inv.line_items = v.map((l, n) => li(n + 1, l.description, l.quantity, l.unit_price, l.amount))
      inv.corrections.push({ field: 'line_items', old_value: '(replaced)', new_value: '(replaced)', created_at: iso(now()) })
    } else {
      inv.corrections.push({ field: k, old_value: inv[k], new_value: v || null, created_at: iso(now()) })
      inv[k] = v === '' ? null : v
    }
  })
  // tiny demo version of the real validation: totals must add up
  const errs = []
  const n = (x) => Number(String(x ?? '').replace(/,/g, ''))
  if (Math.abs(n(inv.subtotal) + n(inv.tax) - n(inv.total)) > 0.02)
    errs.push({ rule: 'total_mismatch', severity: 'error', field: 'total', message: `Subtotal ${inv.subtotal} + tax ${inv.tax} = ${(n(inv.subtotal) + n(inv.tax)).toFixed(2)}, but total is ${inv.total}` })
  const sum = inv.line_items.reduce((s, l) => s + n(l.amount), 0)
  if (inv.line_items.length && Math.abs(sum - n(inv.subtotal)) > 0.05)
    errs.push({ rule: 'subtotal_mismatch', severity: 'error', field: 'subtotal', message: `Line items add up to ${sum.toFixed(2)}, but subtotal is ${inv.subtotal}` })
  if (!inv.customer_name) errs.push({ rule: 'missing_field', severity: 'warning', field: 'customer_name', message: "Field 'customer_name' is missing" })
  inv.validation_errors = errs
  inv.review_status = errs.length ? 'needs_review' : 'corrected'
  inv.confidence = {}
  inv.updated_at = iso(now())
  const d = docs.find((x) => x.id === inv.document_id)
  if (d && d.status !== 'processing') d.status = invoices.some((i) => i.document_id === d.id && i.review_status === 'needs_review') ? 'needs_review' : 'done'
  return wait(withVat(inv))
}
export const answerPayment = (id, paid_by_bank) => {
  const inv = invoices.find((i) => i.id === Number(id))
  const word = (v) => (v == null ? null : v ? 'yes' : 'no')
  inv.corrections.push({ field: 'paid_by_bank', old_value: word(inv.paid_by_bank), new_value: word(paid_by_bank), created_at: iso(now()) })
  inv.paid_by_bank = paid_by_bank
  inv.updated_at = iso(now())
  return wait(withVat(inv))
}
export const downloadPurchaseRows = () => Promise.reject(new Error('The demo has no server to make the file. Sign in to the real app to download it.'))
export const viewOriginal = () => Promise.reject(new Error('The demo keeps no files. Sign in to the real app to see originals.'))
const drop = (list, keep) => list.splice(0, list.length, ...list.filter(keep))
export const deleteDocument = (id) => {
  drop(docs, (d) => d.id !== Number(id))
  drop(invoices, (i) => i.document_id !== Number(id))
  return wait(null)
}
export const deleteAccount = () => wait(null)          // the demo has no account to remove
export const approveInvoice = (id) => {
  const inv = invoices.find((i) => i.id === Number(id)); inv.review_status = 'ok'; inv.updated_at = iso(now())
  const d = docs.find((x) => x.id === inv.document_id)
  if (d && d.status !== 'processing') d.status = invoices.some((i) => i.document_id === d.id && i.review_status === 'needs_review') ? 'needs_review' : 'done'
  return wait(withVat(inv))
}
export const semanticSearch = (q) => wait([
  { document_id: 1, page_number: 1, original_name: 'acme_invoice_0042.pdf', score: 0.82, content: 'Supplier: Acme Supplies Ltd. Item A 2 x 50.00 100.00. Hand sanitizer 500ml 1 x 25.00 25.00. Total: 137.50 USD' },
  { document_id: 3, page_number: 1, original_name: 'supplier_ledger.xlsx', score: 0.61, content: `Demo result for “${q}”: Cleaning service (monthly) 3 x 1500.00 = 4500.00, Laundry service 3677.85` },
])
export const getStats = () => wait({ documents_by_status: {}, invoices_needing_review: invoices.filter((i) => i.review_status === 'needs_review').length })

let profile = { company_name: null, bin: null }
export const getProfile = () => wait(profile)
export const saveProfile = ({ company_name, bin }) => {
  const digits = String(bin).replace(/[\s-]/g, '')
  if (!company_name.trim() || !/^\d{13}$/.test(digits)) return Promise.reject(new Error('422: A BIN has 13 digits, written like 000000000-0000.'))
  profile = { company_name: company_name.trim(), bin: digits }
  return wait(profile)
}
