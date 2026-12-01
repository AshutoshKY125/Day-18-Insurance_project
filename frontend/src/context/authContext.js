import { createContext } from 'react';

/**
 * The shared login state. Kept in its own file (not in AuthProvider.jsx) so that a file
 * exporting a component exports ONLY components: that keeps Vite's hot reload reliable.
 *
 * Shape: { status: 'loading' | 'guest' | 'authenticated', user, login, register, logout }
 */
export const AuthContext = createContext(null);
