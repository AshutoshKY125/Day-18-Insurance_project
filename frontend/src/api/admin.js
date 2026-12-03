/** Back office via the gateway (admin token required): /api/v1/{auth,orders,payments}/admin/... */

import { request } from './client.js';

export const getUserStats = (options) => request('/auth/admin/stats', options);

export const getOrderStats = (options) => request('/orders/admin/stats', options);

export const getPaymentStats = (options) => request('/payments/admin/stats', options);

/** @param {object} filters { status, q, page, page_size } (empty values are dropped) */
export const listAdminOrders = (filters, options) =>
  request('/orders/admin/orders', { ...options, query: filters });

export const getAdminOrder = (id, options) =>
  request(`/orders/admin/orders/${encodeURIComponent(id)}`, options);

/** Same rules as a customer's cancel: before payment, or a free-look refund. */
export const cancelAdminOrder = (id) =>
  request(`/orders/admin/orders/${encodeURIComponent(id)}/cancel`, { method: 'POST' });

/** @param {object} filters { status, q, page, page_size } */
export const listAdminPayments = (filters, options) =>
  request('/payments/admin/payments', { ...options, query: filters });

/** Any issued policy's certificate PDF: resolves to { blob, fileName }. */
export const downloadAdminPolicyDocument = (id) =>
  request(`/orders/admin/orders/${encodeURIComponent(id)}/document`, { responseType: 'file' });

// ------------------------------------------------------------------ claims (validator)
export const getClaimStats = (options) => request('/claims/admin/stats', options);

/** @param {{status?: string, recommendation?: string, q?: string, page?: number}} filters */
export const listAdminClaims = (filters = {}, options) =>
  request('/claims/admin/claims', { ...options, query: filters });

export const getAdminClaim = (id, options) =>
  request(`/claims/admin/claims/${encodeURIComponent(id)}`, options);

/** The officer's final decision: { decision: 'approve'|'reject', note, approved_amount_paise? } */
export const decideClaim = (id, body) =>
  request(`/claims/admin/claims/${encodeURIComponent(id)}/decision`, { method: 'POST', body });

export const reassessClaim = (id) =>
  request(`/claims/admin/claims/${encodeURIComponent(id)}/reassess`, { method: 'POST' });

export const downloadAdminClaimDocument = (id, docId) =>
  request(`/claims/admin/claims/${encodeURIComponent(id)}/documents/${encodeURIComponent(docId)}`, {
    responseType: 'file',
  });

// ------------------------------------------------------------------ e-KYC review
export const getKycStats = (options) => request('/kyc/admin/stats', options);

export const listKycApplications = (filters = {}, options) =>
  request('/kyc/admin/applications', { ...options, query: filters });

export const getKycApplication = (id, options) =>
  request(`/kyc/admin/applications/${encodeURIComponent(id)}`, options);

/** @param {'id_front'|'id_back'|'selfie'} kind resolves to { blob, fileName } */
export const getKycImage = (id, kind) =>
  request(`/kyc/admin/applications/${encodeURIComponent(id)}/images/${kind}`, {
    responseType: 'file',
  });

/** { decision: 'verify'|'reject', note } */
export const reviewKyc = (id, body) =>
  request(`/kyc/admin/applications/${encodeURIComponent(id)}/review`, { method: 'POST', body });

export const reverifyKyc = (id) =>
  request(`/kyc/admin/applications/${encodeURIComponent(id)}/reverify`, { method: 'POST' });

// ------------------------------------------------------------------ data-access guardrails
const reasonHeader = (reason) => ({ 'X-Access-Reason': reason });

/** Unmasked claimant contact; the reason is required and written to the access log. */
export const revealClaimContact = (id, reason) =>
  request(`/claims/admin/claims/${encodeURIComponent(id)}/contact`, {
    headers: reasonHeader(reason),
  });

/** Unmasked KYC mobile and address; the reason is required and audited. */
export const revealKycContact = (id, reason) =>
  request(`/kyc/admin/applications/${encodeURIComponent(id)}/contact`, {
    headers: reasonHeader(reason),
  });

/** The gateway's admin access log, newest first. */
export const getAccessLog = (limit = 200, options) =>
  request('/admin/access-log', { ...options, query: { limit } });
