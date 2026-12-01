import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { renderPage } from '../test/render.jsx';
import { RequireAuth } from './RequireAuth.jsx';

const secret = (
  <RequireAuth>
    <p>My orders</p>
  </RequireAuth>
);

describe('RequireAuth', () => {
  it('sends guests to the login page', () => {
    renderPage(secret, {
      route: '/orders',
      path: '/orders',
      auth: 'guest',
      extraRoutes: { '/login': <p>Login page</p> },
    });
    expect(screen.getByText('Login page')).toBeInTheDocument();
    expect(screen.queryByText('My orders')).not.toBeInTheDocument();
  });

  it('waits while the session is being restored instead of redirecting', () => {
    renderPage(secret, { route: '/orders', path: '/orders', auth: 'loading' });
    expect(screen.getByRole('status')).toHaveTextContent(/checking your session/i);
  });

  it('shows the page to logged-in users', () => {
    renderPage(secret, { route: '/orders', path: '/orders', auth: 'authenticated' });
    expect(screen.getByText('My orders')).toBeInTheDocument();
  });
});
