import { useCallback, useEffect, useMemo, useState } from 'react';

import * as authApi from '../api/auth.js';
import { refreshSession, setAuthFailureListener } from '../api/client.js';
import { clearTokens, getRefreshToken, setTokens } from '../api/tokens.js';
import { AuthContext } from './authContext.js';

/**
 * Owns "who is logged in". On start-up it tries to resume the session from the refresh
 * token in sessionStorage; until that finishes, status is 'loading' so protected pages
 * don't flash a login redirect.
 */
export function AuthProvider({ children }) {
  const [state, setState] = useState(() => ({
    status: getRefreshToken() ? 'loading' : 'guest',
    user: null,
  }));

  useEffect(() => {
    // If any request later finds the session dead (refresh rejected), become a guest.
    setAuthFailureListener(() => setState({ status: 'guest', user: null }));
    return () => setAuthFailureListener(null);
  }, []);

  useEffect(() => {
    if (state.status !== 'loading') return undefined;
    let active = true;
    // refreshSession is single-flight, so React StrictMode running this effect twice in
    // development still sends ONE refresh (two would look like token theft).
    refreshSession()
      .then(() => authApi.me())
      .then((user) => active && setState({ status: 'authenticated', user }))
      .catch(() => {
        if (active) setState({ status: 'guest', user: null });
      });
    return () => {
      active = false;
    };
  }, [state.status]);

  const login = useCallback(async (email, password) => {
    const { user, tokens } = await authApi.login(email, password);
    setTokens(tokens);
    setState({ status: 'authenticated', user });
    return user;
  }, []);

  const register = useCallback(async (data) => {
    const { user, tokens } = await authApi.register(data);
    setTokens(tokens);
    setState({ status: 'authenticated', user });
    return user;
  }, []);

  const logout = useCallback(async () => {
    const refreshToken = getRefreshToken();
    clearTokens();
    setState({ status: 'guest', user: null });
    if (refreshToken) {
      // Revoke server-side too, so a copied refresh token is useless. Best effort: the
      // user is logged out locally even if this request fails.
      await authApi.logout(refreshToken).catch(() => {});
    }
  }, []);

  const value = useMemo(
    () => ({ ...state, login, register, logout }),
    [state, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
