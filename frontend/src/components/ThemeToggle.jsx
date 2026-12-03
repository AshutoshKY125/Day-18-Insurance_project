import { useState } from 'react';

import { applyTheme, currentTheme } from '../utils/theme.js';
import styles from './ThemeToggle.module.css';

/** Switches between the light and the dark theme; the label says what a click will do. */
export function ThemeToggle({ className = '' }) {
  const [theme, setTheme] = useState(currentTheme);
  const next = theme === 'dark' ? 'light' : 'dark';

  return (
    <button
      type="button"
      className={`${styles.toggle} ${className}`}
      aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`}
      onClick={() => {
        applyTheme(next);
        setTheme(next);
      }}
    >
      <span aria-hidden="true">{theme === 'dark' ? '☀' : '☾'}</span>
    </button>
  );
}
