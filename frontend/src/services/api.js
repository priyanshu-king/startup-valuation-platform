/**
 * API Service
 * ===========
 * Centralised Axios instance for all backend API calls.
 * Base URL: /api (proxied by Vite in development), or VITE_API_BASE_URL.
 */

import axios from 'axios'
import { createApiError } from '@/services/apiErrors'
import { resolveBaseUrl } from '@/services/apiBaseUrl'

const BASE_URL = resolveBaseUrl(import.meta.env.VITE_API_BASE_URL)
let csrfToken = ''

const api = axios.create({
  baseURL: BASE_URL,
  timeout: 30_000,
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true,
})

// ── Request Interceptor ───────────────────────────────────
api.interceptors.request.use(
  (config) => {
    if (['post', 'put', 'patch', 'delete'].includes(config.method?.toLowerCase()) && csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken
    }
    if (typeof FormData !== 'undefined' && config.data instanceof FormData) {
      delete config.headers['Content-Type']
    }
    return config
  },
  (error) => Promise.reject(error),
)

// ── Response Interceptor ──────────────────────────────────
api.interceptors.response.use(
  (response) => response,
  (error) => {
    return Promise.reject(createApiError(error))
  },
)

// ════════════════════════════════════════════════════════
// Endpoint Definitions
// ════════════════════════════════════════════════════════

/** Health & System */
export const healthApi = {
  check: () => api.get('/health'),
}

/**
 * Valuations
 * POST /api/valuation/calculate  — run the valuation engine
 * GET  /api/valuation/:id        — retrieve saved result
 */
export const valuationsApi = {
  calculate: (payload) => api.post('/valuation/calculate', payload),
  getById:   (id)      => api.get(`/valuation/${id}`),
}

export const authApi = {
  register: (payload) => api.post('/auth/register', payload),
  login: (payload) => api.post('/auth/login', payload),
  me: () => api.get('/auth/me'),
  session: () => api.get('/auth/session'),
  logout: () => api.post('/auth/logout'),
  requestPasswordReset: (email) => api.post('/auth/password-reset/request', { email }),
  confirmPasswordReset: (token, password) => api.post('/auth/password-reset/confirm', { token, password }),
  confirmEmail: (token) => api.post('/auth/verify-email/confirm', { token }),
  resendVerification: (email) => api.post('/auth/verify-email/resend', { email }),
}

export const reportsApi = {
  list: () => api.get('/reports'),
  get: (id) => api.get(`/reports/${id}`),
  downloadPdf: (id) => api.get(`/reports/${id}/pdf`, { responseType: 'blob' }),
  delete: (id) => api.delete(`/reports/${id}`),
}

/** Account settings, security and data controls. */
export const accountApi = {
  get: () => api.get('/account'),
  updateProfile: (payload) => api.patch('/account/profile', payload),
  setAvatar: (dataUrl) => api.put('/account/avatar', { data_url: dataUrl }),
  removeAvatar: () => api.delete('/account/avatar'),
  updatePreferences: (payload) => api.put('/account/preferences', payload),
  changePassword: (payload) => api.post('/account/password', payload),
  sessions: () => api.get('/account/sessions'),
  revokeSession: (id) => api.delete(`/account/sessions/${id}`),
  revokeOtherSessions: () => api.post('/account/sessions/revoke-others'),
  exportData: () => api.get('/account/export', { responseType: 'blob' }),
  deleteWorkspace: () => api.post('/account/delete-workspace', { confirm: 'DELETE' }),
  deleteAccount: (password) => api.delete('/account', { data: { password } }),
}

/** Saved planning scenarios — results are recomputed by the server on save. */
export const scenariosApi = {
  list: (kind, filters = {}) => api.get('/scenarios', { params: { ...(kind ? { kind } : {}), ...filters } }),
  get: (id) => api.get(`/scenarios/${id}`),
  create: (payload) => api.post('/scenarios', payload),
  update: (id, payload) => api.put(`/scenarios/${id}`, payload),
  delete: (id) => api.delete(`/scenarios/${id}`),
  pdfUrl: (id) => `/scenarios/${id}/pdf`,
  downloadPdf: (id) => api.get(`/scenarios/${id}/pdf`, { responseType: 'blob' }),
  /** Link a financial plan or runway scenario to one of your startups (inputs and results are kept). */
  move: (id, companyId) => api.patch(`/scenarios/${id}/company`, { company_id: Number(companyId) }),
  /** Save a recalculated copy under the same startup. */
  duplicate: (id, name) => api.post(`/scenarios/${id}/duplicate`, name ? { name } : {}),
  /** Calculate without saving (advanced forecast preview). Nothing is stored. */
  calculate: (kind, inputs) => api.post('/scenarios/calculate', { kind, inputs }),
  /** Financial plans only: one CSV, a `case` column, one row per month. */
  downloadCsv: (id) => api.get(`/scenarios/${id}/csv`, { responseType: 'blob' }),
  /** 2–3 of your saved financial plans of one startup, side by side. */
  compare: (ids) => api.get('/scenarios/compare', { params: { ids: ids.join(',') } }),
}

/** Financial insights, recommendations and the what-if simulator (read-only: nothing is saved). */
export const insightsApi = {
  framework: () => api.get('/insights/framework'),
  calculate: (inputs, companyId, settings) => api.post('/insights/calculate', { inputs, company_id: companyId ?? null, ...(settings ? { settings } : {}) }),
  scenario: (id) => api.get(`/insights/scenarios/${id}`),
  whatIfFramework: () => api.get('/insights/what-if/framework'),
  whatIf: (inputs, levers, companyId) => api.post('/insights/what-if', { inputs, levers, company_id: companyId ?? null }),
  scenarioWhatIf: (id, levers) => api.post(`/insights/scenarios/${id}/what-if`, { levers }),
}

/** Local calendar date (YYYY-MM-DD) so "overdue" matches the user's timezone. */
export function localToday(now = new Date()) {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}
const withToday = () => ({ params: { today: localToday() } })

export const roadmapsApi = {
  list: () => api.get('/roadmaps'),
  get: (id) => api.get(`/roadmaps/${id}`),
  create: (payload) => api.post('/roadmaps', payload),
  update: (id, payload) => api.put(`/roadmaps/${id}`, payload),
  delete: (id) => api.delete(`/roadmaps/${id}`),
  track: (id) => api.post(`/roadmaps/${id}/track`, null, withToday()),
  downloadPdf: (id) => api.get(`/roadmaps/${id}/pdf`, { responseType: 'blob' }),
}

export const progressApi = {
  summary: () => api.get('/progress/summary', withToday()),
  listProjects: () => api.get('/projects', withToday()),
  getProject: (id) => api.get(`/projects/${id}`, withToday()),
  createProject: (payload) => api.post('/projects', payload),
  updateProject: (id, payload) => api.put(`/projects/${id}`, payload),
  deleteProject: (id) => api.delete(`/projects/${id}`),
  addMilestone: (projectId, payload) => api.post(`/projects/${projectId}/milestones`, payload),
  updateMilestone: (id, payload) => api.patch(`/milestones/${id}`, payload, withToday()),
  deleteMilestone: (id) => api.delete(`/milestones/${id}`),
  addTask: (milestoneId, payload) => api.post(`/milestones/${milestoneId}/tasks`, payload, withToday()),
  updateTask: (id, payload) => api.patch(`/tasks/${id}`, payload, withToday()),
  deleteTask: (id) => api.delete(`/tasks/${id}`),
  downloadPdf: (id) => api.get(`/projects/${id}/pdf`, { responseType: 'blob' }),
}

/** Startups (companies) the signed-in user manages. Delete needs the exact name as confirmation. */
export const companiesApi = {
  list: () => api.get('/companies'),
  get: (id) => api.get(`/companies/${id}`),
  create: (payload) => api.post('/companies', payload),
  update: (id, payload) => api.patch(`/companies/${id}`, payload),
  delete: (id, confirmName) => api.delete(`/companies/${id}`, { params: { confirm_name: confirmName } }),
}

/** Valuation Lab (DCF, VC Method, Scorecard). The server calculates; saving recomputes. */
export const labApi = {
  defaults: () => api.get('/valuation-lab/defaults'),
  preview: (body) => api.post('/valuation-lab/preview', body),
  runs: (companyId) => api.get(`/valuation-lab/companies/${companyId}/runs`),
  save: (companyId, label, analysis) => api.post(`/valuation-lab/companies/${companyId}/runs`, { label, analysis }),
  deleteRun: (id) => api.delete(`/valuation-lab/runs/${id}`),
  comparison: (companyId, refs) => api.get(`/valuation-lab/companies/${companyId}/comparison`, { params: refs ? { refs } : {} }),
}

/** Investor Readiness Center. The server scores; every record is owner-scoped. */
export const readinessApi = {
  framework: () => api.get('/readiness/framework'),
  get: (companyId) => api.get(`/readiness/companies/${companyId}`),
  updateItem: (companyId, key, changes) => api.patch(`/readiness/companies/${companyId}/items/${key}`, changes),
  importLegacy: (companyId, items) => api.post(`/readiness/companies/${companyId}/import`, { items }),
  snapshots: (companyId) => api.get(`/readiness/companies/${companyId}/snapshots`),
  saveSnapshot: (companyId, note) => api.post(`/readiness/companies/${companyId}/snapshots`, { note }),
  downloadPdf: (companyId, includeNotes) => api.get(`/readiness/companies/${companyId}/report.pdf`, {
    params: { include_notes: includeNotes }, responseType: 'blob',
  }),
}

export const overviewApi = {
  get: (month) => api.get('/overview', { params: { today: localToday(), ...(month ? { month } : {}) } }),
  startups: () => api.get('/startups'),
}

/** Manual payments and user subscription history. */
export const paymentsApi = {
  plans: () => api.get('/payments/plans'),
  instructions: () => api.get('/payments/instructions'),
  qrBlob: () => api.get('/payments/qr', { responseType: 'blob' }),
  submit: (formData) => api.post('/payments/submit', formData, { timeout: 60_000 }),
  mine: () => api.get('/payments/mine'),
  proofBlob: (id) => api.get(`/payments/${id}/proof`, { responseType: 'blob' }),
}

/** Administrator manual payment review and configuration. */
export const adminPaymentsApi = {
  list: (status = 'all') => api.get('/admin/payments', { params: { status } }),
  proofBlob: (id) => api.get(`/admin/payments/${id}/proof`, { responseType: 'blob' }),
  approve: (id, admin_note) => api.post(`/admin/payments/${id}/approve`, { admin_note }),
  reject: (id, rejection_reason, admin_note) => api.post(`/admin/payments/${id}/reject`, { rejection_reason, admin_note }),
  updateNote: (id, admin_note) => api.patch(`/admin/payments/${id}/note`, { admin_note }),
  getSettings: () => api.get('/admin/payment-settings'),
  updateSettings: (payload) => api.put('/admin/payment-settings', payload),
  uploadQr: (formData) => api.put('/admin/payment-settings/qr', formData, { timeout: 60_000 }),
  deleteQr: () => api.delete('/admin/payment-settings/qr'),
}

/** Trigger a browser download for a Blob returned by the API. */
export function saveBlob(blob, filename) {
  const objectUrl = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = objectUrl
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
}

export function setApiCsrfToken(value) {
  csrfToken = value || ''
}

export default api
