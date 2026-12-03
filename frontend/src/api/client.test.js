import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, request, setAuthFailureListener, fileNameFrom } from './client.js';
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from './tokens.js';

function json(status, body, headers = {}) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

const errorBody = (code, message, extra = {}) => ({
  error: { code, message, details: {}, request_id: 'req-1', ...extra },
});

let fetchMock;

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
  clearTokens();
});

afterEach(() => {
  vi.unstubAllGlobals();
  setAuthFailureListener(null);
});

describe('request', () => {
  it('returns parsed JSON and builds the URL with query parameters', async () => {
    fetchMock.mockResolvedValue(json(200, { items: [] }));
    const data = await request('/catalogue/products', {
      query: { category: 'health', q: '', page: 2, insurer: null },
    });
    expect(data).toEqual({ items: [] });
    const url = new URL(fetchMock.mock.calls[0][0]);
    expect(url.pathname).toBe('/api/v1/catalogue/products');
    expect([...url.searchParams]).toEqual([
      ['category', 'health'],
      ['page', '2'],
    ]); // empty and null values are left out
  });

  it('sends JSON, the bearer token and the Idempotency-Key', async () => {
    setTokens({ access_token: 'acc', refresh_token: 'ref-token-long-enough' });
    fetchMock.mockResolvedValue(json(201, { id: 'o1' }));
    await request('/orders', { method: 'POST', body: { a: 1 }, idempotencyKey: 'key-1' });
    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers).toMatchObject({
      Authorization: 'Bearer acc',
      'Content-Type': 'application/json',
      'Idempotency-Key': 'key-1',
    });
    expect(init.body).toBe('{"a":1}');
  });

  it('returns null for 204 No Content', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    expect(await request('/analyzer/analyses/x', { method: 'DELETE' })).toBeNull();
  });

  it('turns the error envelope into an ApiError with field errors', async () => {
    fetchMock.mockResolvedValue(
      json(
        422,
        errorBody('VALIDATION_ERROR', 'The request failed validation.', {
          details: {
            fields: [{ loc: ['body', 'proposer', 'phone'], msg: 'bad phone', type: 'x' }],
          },
        }),
      ),
    );
    const error = await request('/orders', { method: 'POST', body: {} }).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: 'VALIDATION_ERROR', requestId: 'req-1' });
    expect(error.fieldErrors()).toEqual({ 'proposer.phone': 'bad phone' });
    expect(error.isAmbiguous).toBe(false);
  });

  it('reads Retry-After on 429', async () => {
    fetchMock.mockResolvedValue(
      json(429, errorBody('RATE_LIMITED', 'Too many requests.'), { 'Retry-After': '7' }),
    );
    const error = await request('/vehicles/X/insurance-status').catch((e) => e);
    expect(error.retryAfter).toBe(7);
  });

  it('reports a network failure as an ambiguous NETWORK_ERROR', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));
    const error = await request('/orders').catch((e) => e);
    expect(error).toMatchObject({ status: 0, code: 'NETWORK_ERROR', isAmbiguous: true });
  });

  it('gives up after the timeout', async () => {
    fetchMock.mockImplementation(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          init.signal.addEventListener('abort', () => reject(new DOMException('x', 'AbortError')));
        }),
    );
    const error = await request('/orders', { timeoutMs: 20 }).catch((e) => e);
    expect(error.code).toBe('TIMEOUT');
  });

  it('copes with a non-JSON error page from a proxy', async () => {
    fetchMock.mockResolvedValue(new Response('<html>Bad Gateway</html>', { status: 502 }));
    const error = await request('/orders').catch((e) => e);
    expect(error).toMatchObject({ status: 502, code: 'HTTP_502' });
  });
});

describe('token refresh', () => {
  it('refreshes ONCE for concurrent 401s, then retries each request', async () => {
    setTokens({ access_token: 'expired', refresh_token: 'refresh-1-long-enough' });
    let releaseRefresh;
    const refreshGate = new Promise((resolve) => {
      releaseRefresh = resolve;
    });
    fetchMock.mockImplementation(async (url, init) => {
      if (url.endsWith('/auth/refresh')) {
        await refreshGate; // hold the refresh open so both 401s pile up behind it
        return json(200, { access_token: 'fresh', refresh_token: 'refresh-2-long-enough' });
      }
      return init.headers.Authorization === 'Bearer fresh'
        ? json(200, { url })
        : json(401, errorBody('UNAUTHORIZED', 'Token expired.'));
    });

    const both = Promise.all([request('/orders'), request('/notifications')]);
    await vi.waitFor(() => expect(refreshCallCount()).toBe(1));
    releaseRefresh();
    const results = await both;

    expect(results).toHaveLength(2);
    expect(refreshCallCount()).toBe(1); // two parallel refreshes would look like token theft
    expect(getAccessToken()).toBe('fresh');
    expect(getRefreshToken()).toBe('refresh-2-long-enough');
  });

  it('logs out when the refresh token is rejected', async () => {
    setTokens({ access_token: 'expired', refresh_token: 'refresh-1-long-enough' });
    const onFailure = vi.fn();
    setAuthFailureListener(onFailure);
    fetchMock.mockImplementation(async (url) =>
      url.endsWith('/auth/refresh')
        ? json(401, errorBody('TOKEN_REUSED', 'Session ended.'))
        : json(401, errorBody('UNAUTHORIZED', 'Token expired.')),
    );

    await expect(request('/orders')).rejects.toMatchObject({ code: 'TOKEN_REUSED' });
    expect(onFailure).toHaveBeenCalledOnce();
    expect(getRefreshToken()).toBeNull();
  });

  it('keeps the session if the refresh merely hit a network error', async () => {
    setTokens({ access_token: 'expired', refresh_token: 'refresh-1-long-enough' });
    fetchMock.mockImplementation(async (url) => {
      if (url.endsWith('/auth/refresh')) throw new TypeError('offline');
      return json(401, errorBody('UNAUTHORIZED', 'Token expired.'));
    });
    await expect(request('/orders')).rejects.toMatchObject({ code: 'NETWORK_ERROR' });
    expect(getRefreshToken()).toBe('refresh-1-long-enough');
  });

  it('never tries to refresh for the auth endpoints themselves', async () => {
    setTokens({ access_token: 'x', refresh_token: 'refresh-1-long-enough' });
    fetchMock.mockResolvedValue(json(401, errorBody('INVALID_CREDENTIALS', 'Wrong password.')));
    await expect(request('/auth/login', { method: 'POST', body: {} })).rejects.toMatchObject({
      code: 'INVALID_CREDENTIALS',
    });
    expect(fetchMock).toHaveBeenCalledOnce();
  });
});

function refreshCallCount() {
  return fetchMock.mock.calls.filter(([url]) => url.endsWith('/auth/refresh')).length;
}

describe('file downloads', () => {
  it('returns the blob and the suggested file name', async () => {
    fetchMock.mockResolvedValue(
      new Response('%PDF-1.7', {
        status: 200,
        headers: {
          'Content-Type': 'application/pdf',
          'Content-Disposition': 'attachment; filename="a.pdf"; filename*=UTF-8\'\'IW%2FHLT.pdf',
        },
      }),
    );
    const file = await request('/orders/o1/document', { responseType: 'file' });
    expect(file.blob.size).toBe('%PDF-1.7'.length);
    expect(file.fileName).toBe('IW/HLT.pdf');
    expect(fetchMock.mock.calls[0][1].headers.Accept).toContain('application/pdf');
  });

  it('still turns a JSON error into an ApiError', async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ error: { code: 'POLICY_NOT_ISSUED', message: 'No.' } }), {
        status: 409,
      }),
    );
    await expect(request('/orders/o1/document', { responseType: 'file' })).rejects.toMatchObject({
      status: 409,
      code: 'POLICY_NOT_ISSUED',
    });
  });

  it.each([
    [null, 'download'],
    ['attachment; filename="policy.pdf"', 'policy.pdf'],
    ['attachment; filename="_.pdf"; filename*=UTF-8\'\'%E0%A4%AA.pdf', '\u092a.pdf'],
    ['attachment; filename="x.pdf"; filename*=UTF-8\'\'%E0%A4', 'x.pdf'],
  ])('reads the file name from %s', (header, expected) => {
    expect(fileNameFrom(header)).toBe(expected);
  });
});
