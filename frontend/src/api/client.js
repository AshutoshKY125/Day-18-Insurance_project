/**
 * The ONLY place that talks HTTP. Every feature module (auth.js, catalogue.js...) calls
 * `request()`, so base URL, auth header, timeouts, error normalisation and token refresh
 * are implemented exactly once.
 */

import { clearTokens, getAccessToken, getRefreshToken, setTokens } from './tokens.js';

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1'
).replace(/\/+$/, '');

const DEFAULT_TIMEOUT_MS = 15_000;

/** Every failure, whatever its cause, reaches the UI as one of these. */
export class ApiError extends Error {
  /**
   * @param {object} p
   * @param {number} p.status HTTP status, or 0 when no response arrived (offline, timeout)
   * @param {string} p.code machine-readable code from the error envelope, e.g. EMAIL_TAKEN
   * @param {string} p.message human-readable text, safe to show
   * @param {object} [p.details] extra data, e.g. { fields: [...] } for validation errors
   * @param {string|null} [p.requestId] correlation id: quote it when reporting a problem
   * @param {number|null} [p.retryAfter] seconds to wait (429 / 503)
   */
  constructor({ status, code, message, details = {}, requestId = null, retryAfter = null }) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
    this.retryAfter = retryAfter;
  }

  /**
   * Validation errors as { "proposer.phone": "message" }. FastAPI reports locations like
   * ["body", "proposer", "phone"]; the leading "body"/"query" part is dropped.
   */
  fieldErrors() {
    const out = {};
    for (const item of this.details?.fields ?? []) {
      const loc = (item.loc ?? []).filter(
        (part, i) => !(i === 0 && ['body', 'query'].includes(part)),
      );
      out[loc.join('.') || '_'] = item.msg;
    }
    return out;
  }

  /** True when the request may have reached the server but we don't know the outcome. */
  get isAmbiguous() {
    return this.status === 0 || this.status >= 500;
  }
}

export function isAbortError(error) {
  return error?.name === 'AbortError';
}

// ------------------------------------------------------------------ session refresh
let authFailureListener = null;

/** The auth context registers here to learn that the session is gone for good. */
export function setAuthFailureListener(listener) {
  authFailureListener = listener;
}

let refreshInFlight = null;

/**
 * Swap the refresh token for a new pair. SINGLE-FLIGHT: if five requests get a 401 at the
 * same moment, they all wait for ONE refresh. Five parallel refreshes would present the
 * same refresh token five times, and auth-service would treat the 2nd..5th as a stolen
 * token and revoke the whole session.
 */
export function refreshSession() {
  if (!refreshInFlight) {
    refreshInFlight = doRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

async function doRefresh() {
  const refreshToken = getRefreshToken();
  if (!refreshToken) {
    throw new ApiError({ status: 401, code: 'NOT_LOGGED_IN', message: 'Please log in.' });
  }
  try {
    const pair = await send('/auth/refresh', {
      method: 'POST',
      body: { refresh_token: refreshToken },
      auth: false,
    });
    setTokens(pair);
    return pair;
  } catch (error) {
    // A definite "no" from the server ends the session. A network blip does not.
    if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
      clearTokens();
      authFailureListener?.();
    }
    throw error;
  }
}

// --------------------------------------------------------------------- the request
/**
 * Call the gateway and return the parsed JSON body (null for 204).
 *
 * @param {string} path e.g. "/catalogue/products"
 * @param {object} [options]
 * @param {string} [options.method]
 * @param {object|FormData} [options.body] objects are sent as JSON, FormData as multipart
 * @param {Record<string, string|number|boolean|null|undefined>} [options.query]
 * @param {boolean} [options.auth] attach the access token if we have one (default true)
 * @param {string} [options.idempotencyKey] sent as the Idempotency-Key header
 * @param {number} [options.timeoutMs]
 * @param {AbortSignal} [options.signal] lets a component cancel when it unmounts
 * @param {'json'|'file'} [options.responseType] 'file' resolves to { blob, fileName }
 * @throws {ApiError}
 */
export async function request(path, options = {}) {
  const { auth = true } = options;
  try {
    return await send(path, options);
  } catch (error) {
    const canRefresh =
      error instanceof ApiError &&
      error.status === 401 &&
      auth &&
      !path.startsWith('/auth/') &&
      getRefreshToken() !== null;
    if (!canRefresh) throw error;
    await refreshSession(); // throws (and logs out) if the session is really over
    return send(path, options); // retry exactly once with the new access token
  }
}

async function send(path, options) {
  const {
    method = 'GET',
    body,
    query,
    headers = {},
    auth = true,
    idempotencyKey,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal,
    responseType = 'json',
  } = options;

  // A file download still gets JSON when it fails (the error envelope), so accept both.
  const accept =
    responseType === 'file' ? 'application/pdf, image/*, application/json' : 'application/json';
  const finalHeaders = { Accept: accept, ...headers };
  let payload;
  if (body instanceof FormData) {
    payload = body; // the browser sets multipart Content-Type with its boundary itself
  } else if (body !== undefined) {
    payload = JSON.stringify(body);
    finalHeaders['Content-Type'] = 'application/json';
  }
  const token = auth ? getAccessToken() : null;
  if (token) finalHeaders.Authorization = `Bearer ${token}`;
  if (idempotencyKey) finalHeaders['Idempotency-Key'] = idempotencyKey;

  // One controller aborts on EITHER our timeout or the caller's signal.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const forwardAbort = () => controller.abort();
  signal?.addEventListener('abort', forwardAbort);

  let response;
  try {
    response = await fetch(buildUrl(path, query), {
      method,
      headers: finalHeaders,
      body: payload,
      signal: controller.signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error; // the caller cancelled; it will ignore this
    if (controller.signal.aborted) {
      throw new ApiError({
        status: 0,
        code: 'TIMEOUT',
        message: 'The server took too long to answer. Please try again.',
      });
    }
    throw new ApiError({
      status: 0,
      code: 'NETWORK_ERROR',
      message: 'Cannot reach InsureWise. Check your connection and try again.',
    });
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', forwardAbort);
  }
  return responseType === 'file' && response.ok ? readFile(response) : parse(response);
}

/** A successful file download: the bytes plus the name the server suggested. */
async function readFile(response) {
  const blob = await response.blob();
  return { blob, fileName: fileNameFrom(response.headers.get('Content-Disposition')) };
}

/**
 * The file name from a Content-Disposition header. Prefers the RFC 5987 form
 * (filename*=UTF-8''...) because it keeps non-English names exactly.
 */
export function fileNameFrom(header) {
  if (!header) return 'download';
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1]);
    } catch {
      // malformed: fall back to the plain form below
    }
  }
  const plain = /filename="([^"]+)"/i.exec(header);
  return plain ? plain[1] : 'download';
}

function buildUrl(path, query) {
  const url = new URL(`${API_BASE_URL}${path}`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, value);
  }
  return url.toString();
}

async function parse(response) {
  if (response.status === 204) return null;
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null; // e.g. an HTML error page from a proxy
    }
  }
  if (response.ok) return data;

  const envelope = data?.error ?? {};
  throw new ApiError({
    status: response.status,
    code: envelope.code ?? `HTTP_${response.status}`,
    message: envelope.message ?? FALLBACK_MESSAGES[response.status] ?? 'Something went wrong.',
    details: envelope.details ?? {},
    requestId: envelope.request_id ?? response.headers.get('X-Request-ID'),
    retryAfter: parseRetryAfter(response.headers.get('Retry-After')),
  });
}

const FALLBACK_MESSAGES = {
  401: 'Please log in.',
  403: 'You are not allowed to do that.',
  404: 'Not found.',
  429: 'Too many requests. Please wait a moment.',
  502: 'A service is not responding properly. Please try again.',
  503: 'A service is temporarily unavailable. Please try again shortly.',
  504: 'A service took too long to answer. Please try again.',
};

function parseRetryAfter(value) {
  if (!value) return null;
  const seconds = Number(value);
  return Number.isFinite(seconds) && seconds >= 0 ? Math.ceil(seconds) : null;
}
