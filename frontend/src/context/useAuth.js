import { useContext } from 'react';

import { AuthContext } from './authContext.js';

/** Read the login state from any component below <AuthProvider>. */
export function useAuth() {
  const value = useContext(AuthContext);
  if (value === null) throw new Error('useAuth must be used inside <AuthProvider>');
  return value;
}
