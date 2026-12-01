/** catalogue-service via the gateway (public): /api/v1/catalogue/... */

import { request } from './client.js';

export const listCategories = (options) => request('/catalogue/categories', options);

export const listInsurers = (options) => request('/catalogue/insurers', options);

/**
 * @param {object} filters { category, insurer, plan_type, q, max_premium_paise, min_rating,
 *   sort, page, page_size }
 */
export const listProducts = (filters, options) =>
  request('/catalogue/products', { ...options, query: filters });

export const getProduct = (slug, options) =>
  request(`/catalogue/products/${encodeURIComponent(slug)}`, options);

export const compareProducts = (slugs, options) =>
  request('/catalogue/compare', { ...options, query: { slugs: slugs.join(',') } });

/** @param {object} inputs a HealthQuoteRequest / MotorQuoteRequest / TermQuoteRequest */
export const quoteProduct = (slug, inputs, options) =>
  request(`/catalogue/products/${encodeURIComponent(slug)}/quote`, {
    ...options,
    method: 'POST',
    body: inputs,
  });
