/** policy-analyzer-service via the gateway: /api/v1/analyzer/... */

import { request } from './client.js';

const ANALYSIS_TIMEOUT_MS = 60_000; // the gateway allows the analyzer 30 s; leave headroom

/**
 * Upload a PDF. Guests get the report only; with a login the report is also saved.
 * @param {File} file
 * @param {'auto'|'health'|'motor'} policyType
 * @param {{ keepOriginal?: boolean }} [options] keepOriginal: store the PDF too (logged in)
 */
export function analysePolicy(
  file,
  policyType = 'auto',
  { keepOriginal = false, ...options } = {},
) {
  const form = new FormData();
  form.append('file', file);
  form.append('policy_type', policyType);
  if (keepOriginal) form.append('keep_original', 'true');
  return request('/analyzer/analyses', {
    ...options,
    method: 'POST',
    body: form,
    timeoutMs: ANALYSIS_TIMEOUT_MS,
  });
}

export const listAnalyses = (page = 1, options) =>
  request('/analyzer/analyses', { ...options, query: { page, page_size: 10 } });

export const getAnalysis = (id, options) =>
  request(`/analyzer/analyses/${encodeURIComponent(id)}`, options);

export const deleteAnalysis = (id) =>
  request(`/analyzer/analyses/${encodeURIComponent(id)}`, { method: 'DELETE' });

/** The PDF a user chose to keep: resolves to { blob, fileName }. */
export const downloadOriginal = (id) =>
  request(`/analyzer/analyses/${encodeURIComponent(id)}/original`, { responseType: 'file' });
