/** policy-search-service via the gateway (public): /api/v1/search/... */

import { request } from './client.js';

/** Natural-language search; each result explains itself with exact brochure lines. */
export const searchPolicies = (query, options) =>
  request('/search/policies', { ...options, method: 'POST', body: { query, top: 5 } });

/** A follow-up question answered only from one policy's brochure. */
export const askPolicy = (productSlug, question, options) =>
  request('/search/ask', {
    ...options,
    method: 'POST',
    body: { product_slug: productSlug, question },
  });

export const searchExamples = (options) => request('/search/examples', options);
