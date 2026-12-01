/**
 * Where the login tokens live in the browser.
 *
 * - The ACCESS token (15 min) is kept only in memory: a page reload forgets it, and
 *   nothing on disk can be read by another tab, extension or leftover session.
 * - The REFRESH token (7 days) is kept in sessionStorage so a reload doesn't log you out;
 *   it disappears when the tab is closed. auth-service rotates it on every use and treats
 *   a reused one as theft (the whole session is revoked).
 *
 * Trade-off and alternatives (httpOnly cookies via a backend-for-frontend): ADR 0013.
 */

const REFRESH_KEY = 'insurewise.refresh_token';

let accessToken = null;

function storage() {
  try {
    return window.sessionStorage;
  } catch {
    return null; // storage can be disabled (privacy mode, strict browser settings)
  }
}

export function getAccessToken() {
  return accessToken;
}

export function getRefreshToken() {
  try {
    return storage()?.getItem(REFRESH_KEY) ?? null;
  } catch {
    return null;
  }
}

/** Store a token pair as returned by auth-service ({ access_token, refresh_token }). */
export function setTokens({ access_token: access, refresh_token: refresh }) {
  accessToken = access;
  try {
    storage()?.setItem(REFRESH_KEY, refresh);
  } catch {
    // Without storage the session simply won't survive a reload.
  }
}

export function clearTokens() {
  accessToken = null;
  try {
    storage()?.removeItem(REFRESH_KEY);
  } catch {
    // nothing to clear
  }
}
