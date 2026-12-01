import { Navigate, useLocation } from 'react-router-dom';

import { useAuth } from '../context/useAuth.js';
import { Loading } from './Loading.jsx';

/**
 * Wrap pages that need a login. Guests are sent to /login, remembering where they were
 * going (location.state.from) so login can bring them straight back.
 *
 * This is a CONVENIENCE, not security: the gateway enforces login on every request.
 */
export function RequireAuth({ children }) {
  const { status } = useAuth();
  const location = useLocation();

  if (status === 'loading') return <Loading label="Checking your session…" />;
  if (status === 'guest') {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return children;
}
