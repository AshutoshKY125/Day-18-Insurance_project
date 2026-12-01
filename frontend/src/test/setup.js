// Runs before every test file (vite.config.js -> test.setupFiles).
import '@testing-library/jest-dom/vitest'; // adds matchers like toBeInTheDocument()

import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

afterEach(() => {
  cleanup(); // unmount whatever the test rendered
  window.sessionStorage.clear(); // no login state leaks between tests
});
