/**
 * Light / dark theme preference.
 *
 * The choice is a harmless display preference, so it is kept in localStorage (the one thing
 * stored there; tokens never are). `public/theme-init.js` applies it before the first paint.
 * Without a saved choice the operating system's setting decides (CSS prefers-color-scheme).
 */

export const THEME_KEY = 'insurewise-theme';

/** The theme currently shown: the saved choice, else the system setting. */
export function currentTheme() {
  const set = document.documentElement.dataset.theme;
  if (set === 'light' || set === 'dark') return set;
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

/** Show `theme` now and remember it. */
export function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    window.localStorage.setItem(THEME_KEY, theme);
  } catch {
    // storage blocked: the choice lasts for this page only
  }
}
