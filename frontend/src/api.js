// Real API by default. Set VITE_MOCK=1 to browse the interface with built-in sample data (no backend needed).
import * as real from './realApi.js'
import * as mock from './mockApi.js'

const impl = import.meta.env.VITE_MOCK === '1' ? mock : real

export const MOCK = impl === mock
export const getToken = impl.getToken
export const getEmail = impl.getEmail
export const clearSession = impl.clearSession
export const login = impl.login
export const signup = impl.signup
export const uploadFiles = impl.uploadFiles
export const listDocuments = impl.listDocuments
export const getDocument = impl.getDocument
export const getPages = impl.getPages
export const getDocInvoices = impl.getDocInvoices
export const viewOriginal = impl.viewOriginal
export const deleteDocument = impl.deleteDocument
export const deleteAccount = impl.deleteAccount
export const reprocess = impl.reprocess
export const reprocessFailed = impl.reprocessFailed
export const searchInvoices = impl.searchInvoices
export const getInvoice = impl.getInvoice
export const patchInvoice = impl.patchInvoice
export const approveInvoice = impl.approveInvoice
export const answerPayment = impl.answerPayment
export const downloadPurchaseRows = impl.downloadPurchaseRows
export const getVatSummary = impl.getVatSummary
export const semanticSearch = impl.semanticSearch
export const getStats = impl.getStats
export const getProfile = impl.getProfile
export const saveProfile = impl.saveProfile
