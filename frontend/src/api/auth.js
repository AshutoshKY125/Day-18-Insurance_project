/** auth-service via the gateway: /api/v1/auth/... */

import { request } from './client.js';

export const register = (data) =>
  request('/auth/register', { method: 'POST', body: data, auth: false });

export const login = (email, password) =>
  request('/auth/login', { method: 'POST', body: { email, password }, auth: false });

export const logout = (refreshToken) =>
  request('/auth/logout', {
    method: 'POST',
    body: { refresh_token: refreshToken },
    auth: false,
  });

export const me = (options) => request('/auth/me', options);
