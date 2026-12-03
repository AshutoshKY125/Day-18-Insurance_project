/** order-service + payment-service via the gateway (login required). */

import { request } from './client.js';

/**
 * Create an order. The SAME idempotencyKey must be sent again if the request is retried
 * after a timeout, so the server returns the first order instead of creating a second.
 */
export const createOrder = (body, idempotencyKey) =>
  request('/orders', { method: 'POST', body, idempotencyKey });

export const listOrders = (page = 1, options) =>
  request('/orders', { ...options, query: { page, page_size: 10 } });

export const getOrder = (id, options) => request(`/orders/${encodeURIComponent(id)}`, options);

/** The policy certificate PDF of an issued policy: resolves to { blob, fileName }. */
export const downloadPolicyDocument = (id) =>
  request(`/orders/${encodeURIComponent(id)}/document`, { responseType: 'file' });

export const retryPayment = (id) =>
  request(`/orders/${encodeURIComponent(id)}/payment`, { method: 'POST' });

export const cancelOrder = (id) =>
  request(`/orders/${encodeURIComponent(id)}/cancel`, { method: 'POST' });

export const listPaymentMethods = (options) => request('/payments/methods', options);

/** Pay with one of the mock gateway's named test methods (never a card number). */
export const confirmPayment = (intentId, paymentMethod) =>
  request(`/payments/intents/${encodeURIComponent(intentId)}/confirm`, {
    method: 'POST',
    body: { payment_method: paymentMethod },
  });
