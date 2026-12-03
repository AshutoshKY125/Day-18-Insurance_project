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
