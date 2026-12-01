/** notification-service inbox via the gateway (login required). */

import { request } from './client.js';

/** The latest 50 messages as { items }. (Not paginated yet: see the frontend README.) */
export const listInbox = (options) => request('/notifications', options);

export const getMessage = (id, options) =>
  request(`/notifications/${encodeURIComponent(id)}`, options);
