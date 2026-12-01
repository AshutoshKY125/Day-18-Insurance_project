import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import * as authApi from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { getAccessToken, getRefreshToken } from '../api/tokens.js';
import { AuthProvider } from '../context/AuthProvider.jsx';
import { DEMO_USER } from '../test/render.jsx';
import { LoginPage } from './LoginPage.jsx';

vi.mock('../api/auth.js', () => ({
  login: vi.fn(),
  register: vi.fn(),
  logout: vi.fn(),
  me: vi.fn(),
}));

/** The REAL AuthProvider this time: login must store tokens and update the context. */
function renderLogin(entry) {
  render(
    <AuthProvider>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/orders" element={<p>Orders page</p>} />
          <Route path="/" element={<p>Home page</p>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>,
  );
  return userEvent.setup();
}

describe('LoginPage', () => {
  it('logs in, keeps the access token in memory only, and returns to where the user was going', async () => {
    authApi.login.mockResolvedValue({
      user: DEMO_USER,
      tokens: {
        access_token: 'acc',
        refresh_token: 'refresh-token-value',
        token_type: 'bearer',
        expires_in: 900,
      },
    });
    const user = renderLogin({ pathname: '/login', state: { from: { pathname: '/orders' } } });

    expect(screen.getByText(/please log in to continue/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/email/i), 'asha.rao@example.in');
    await user.type(screen.getByLabelText(/password/i), 'Password@123');
    await user.click(screen.getByRole('button', { name: /log in/i }));

    expect(await screen.findByText('Orders page')).toBeInTheDocument();
    expect(authApi.login).toHaveBeenCalledWith('asha.rao@example.in', 'Password@123');
    expect(getAccessToken()).toBe('acc');
    expect(window.sessionStorage.getItem('insurewise.refresh_token')).toBe('refresh-token-value');
    expect(getRefreshToken()).toBe('refresh-token-value');
  });

  it('shows the server message for wrong credentials', async () => {
    authApi.login.mockRejectedValue(
      new ApiError({
        status: 401,
        code: 'INVALID_CREDENTIALS',
        message: 'Wrong email or password.',
      }),
    );
    const user = renderLogin('/login');
    await user.type(screen.getByLabelText(/email/i), 'a@b.in');
    await user.type(screen.getByLabelText(/password/i), 'nope1234');
    await user.click(screen.getByRole('button', { name: /log in/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong email or password.');
    expect(screen.getByRole('button', { name: /log in/i })).toBeEnabled();
  });
});
