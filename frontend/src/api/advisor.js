/** coverage-advisor-service via the gateway: /api/v1/advisor/... */

import { request } from './client.js';

/** @param {object} profile the ProfileIn questionnaire, money in paise */
export const createPlan = (profile, options) =>
  request('/advisor/plans', { ...options, method: 'POST', body: profile });

export const listPlans = (page = 1, options) =>
  request('/advisor/plans', { ...options, query: { page, page_size: 10 } });

export const getPlan = (id, options) =>
  request(`/advisor/plans/${encodeURIComponent(id)}`, options);

export const deletePlan = (id) =>
  request(`/advisor/plans/${encodeURIComponent(id)}`, { method: 'DELETE' });
