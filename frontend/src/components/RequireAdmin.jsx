import { Navigate, useLocation } from 'react-router-dom';

import { useAuth } from '../context/useAuth.js';
import { EmptyState } from './EmptyState.jsx';
import { Loading } from './Loading.jsx';

/**
 * Wrap back-office pages. Guests go to /login; logged-in customers see a polite refusal.
 *
 * A CONVENIENCE, not security: the gateway and each service reject non-admin tokens (403).
 */
export function RequireAdmin({ children }) {
  const { status, user } = useAuth();
  const location = useLocation();

  if (status === 'loading') return <Loading label="Checking your session…" />;
  if (status === 'guest') return <Navigate to="/login" replace state={{ from: location }} />;
  if (user?.role !== 'admin') {
    return (
      <EmptyState title="Administrators only">
        <p>This area is for InsureWise staff. Your account does not have admin access.</p>
      </EmptyState>
    );
  }
  return children;
}
