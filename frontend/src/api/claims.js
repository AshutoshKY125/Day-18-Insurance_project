/** claims-service via the gateway: /api/v1/claims/... (login required). */

import { request } from './client.js';

const UPLOAD_TIMEOUT_MS = 60_000;

/** Claim types, their form fields and required documents (drives the claim form). */
export const getClaimRequirements = (options) => request('/claims/requirements', options);

export const createClaim = (body) => request('/claims', { method: 'POST', body });

export const listClaims = (page = 1, options) =>
  request('/claims', { ...options, query: { page, page_size: 10 } });

export const getClaim = (id, options) => request(`/claims/${encodeURIComponent(id)}`, options);

export const deleteClaim = (id) =>
  request(`/claims/${encodeURIComponent(id)}`, { method: 'DELETE' });

/**
 * Attach one proof PDF to a draft claim.
 * @param {string} id claim id
 * @param {string} docType a document type key from the requirements
 * @param {File} file
 */
export function uploadClaimDocument(id, docType, file) {
  const form = new FormData();
  form.append('file', file);
  form.append('doc_type', docType);
  return request(`/claims/${encodeURIComponent(id)}/documents`, {
    method: 'POST',
    body: form,
    timeoutMs: UPLOAD_TIMEOUT_MS,
  });
}

export const removeClaimDocument = (id, docId) =>
  request(`/claims/${encodeURIComponent(id)}/documents/${encodeURIComponent(docId)}`, {
    method: 'DELETE',
  });

export const downloadClaimDocument = (id, docId) =>
  request(`/claims/${encodeURIComponent(id)}/documents/${encodeURIComponent(docId)}`, {
    responseType: 'file',
  });

/** Submit with the customer's declaration; the AI checks then run in the background. */
export const submitClaim = (id) =>
  request(`/claims/${encodeURIComponent(id)}/submit`, {
    method: 'POST',
    body: { declaration: true },
  });
