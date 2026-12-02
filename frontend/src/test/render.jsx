import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { vi } from 'vitest';

import { AuthContext } from '../context/authContext.js';

export const DEMO_USER = {
  id: 7,
  email: 'asha.rao@example.in',
  full_name: 'Asha Rao',
  phone: '9876543210',
  role: 'customer',
  created_at: '2026-01-15T05:30:00Z',
};

/**
 * Shows the current URL so tests can assert where navigation went. A plain <div>, not
 * <output>: <output> has the implicit ARIA role "status" and would confuse role queries.
 */
function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname + location.search}</div>;
}

/**
 * Render a page inside a router and a FAKE auth context (no network).
 *
 * @param {JSX.Element} ui the page element
 * @param {object} [options]
 * @param {string|object} [options.route] initial URL, or { pathname, state }
 * @param {string} [options.path] route pattern the page is mounted at, e.g. "/orders/:orderId"
 * @param {'guest'|'authenticated'|'loading'} [options.auth]
 * @param {'customer'|'admin'} [options.role] role of the authenticated user
 * @param {Record<string, JSX.Element>} [options.extraRoutes] other routes (navigation targets)
 */
export function renderPage(
  ui,
  {
    route = '/',
    path = '*',
    auth = 'guest',
    role = 'customer',
    extraRoutes = {},
    userEventOptions,
  } = {},
) {
  const authValue = {
    status: auth,
    user: auth === 'authenticated' ? { ...DEMO_USER, role } : null,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  };
  const user = userEvent.setup(userEventOptions);
  const result = render(
    <AuthContext.Provider value={authValue}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path} element={ui} />
          {Object.entries(extraRoutes).map(([p, element]) => (
            <Route key={p} path={p} element={element} />
          ))}
        </Routes>
        <LocationProbe />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
  return { ...result, user, authValue };
}
