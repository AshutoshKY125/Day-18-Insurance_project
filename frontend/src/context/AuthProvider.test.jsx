import { act, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import * as authApi from '../api/auth.js';
import * as client from '../api/client.js';
import { getAccessToken, getRefreshToken, setTokens } from '../api/tokens.js';
import { DEMO_USER } from '../test/render.jsx';
import { AuthProvider } from './AuthProvider.jsx';
import { useAuth } from './useAuth.js';

vi.mock('../api/auth.js', () => ({
  login: vi.fn(),
  register: vi.fn(),
  logout: vi.fn(),
  me: vi.fn(),
}));

let auth;
function Probe() {
  auth = useAuth();
  return <p>status: {auth.status}</p>;
}

function renderProvider() {
  return render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
}

describe('AuthProvider', () => {
  it('starts as a guest when there is no saved session', () => {
    renderProvider();
    expect(screen.getByText('status: guest')).toBeInTheDocument();
  });

  it('resumes a saved session after a page reload (refresh token -> new tokens -> /me)', async () => {
    window.sessionStorage.setItem('insurewise.refresh_token', 'saved-refresh-token');
    const refresh = vi
      .spyOn(client, 'refreshSession')
      .mockImplementation(async () => setTokens({ access_token: 'acc2', refresh_token: 'r2' }));
    authApi.me.mockResolvedValue(DEMO_USER);

    renderProvider();
    expect(screen.getByText('status: loading')).toBeInTheDocument(); // no flash of "logged out"
    expect(await screen.findByText('status: authenticated')).toBeInTheDocument();
    expect(refresh).toHaveBeenCalledOnce();
    expect(auth.user).toEqual(DEMO_USER);
  });

  it('becomes a guest if the saved session has expired', async () => {
    window.sessionStorage.setItem('insurewise.refresh_token', 'old-refresh-token');
    vi.spyOn(client, 'refreshSession').mockRejectedValue(
      new client.ApiError({ status: 401, code: 'TOKEN_EXPIRED', message: 'Expired.' }),
    );
    renderProvider();
    expect(await screen.findByText('status: guest')).toBeInTheDocument();
  });

  it('logs out locally even if revoking on the server fails', async () => {
    authApi.login.mockResolvedValue({
      user: DEMO_USER,
      tokens: { access_token: 'acc', refresh_token: 'refresh-to-revoke' },
    });
    authApi.logout.mockRejectedValue(new Error('offline'));
    renderProvider();

    await act(() => auth.login('asha.rao@example.in', 'Password@123'));
    expect(screen.getByText('status: authenticated')).toBeInTheDocument();

    await act(() => auth.logout());
    expect(screen.getByText('status: guest')).toBeInTheDocument();
    expect(authApi.logout).toHaveBeenCalledWith('refresh-to-revoke');
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
  });
});
