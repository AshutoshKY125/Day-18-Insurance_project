/** vehicle-status-service via the gateway (public, rate-limited): /api/v1/vehicles/... */

import { request } from './client.js';

export const insuranceStatus = (registrationNumber, options) =>
  request(`/vehicles/${encodeURIComponent(registrationNumber)}/insurance-status`, {
    ...options,
    auth: false, // public lookup: never send who is asking
  });
