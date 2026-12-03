// Applies the saved light/dark choice before the page paints (no flash of the wrong theme).
// A separate file, not an inline script, because the Content-Security-Policy allows only
// scripts from our own origin. Without a saved choice the system setting is used (CSS).
(function () {
  try {
    var saved = window.localStorage.getItem('insurewise-theme');
    if (saved === 'light' || saved === 'dark') document.documentElement.dataset.theme = saved;
  } catch {
    // storage blocked (private mode): fall back to the system setting
  }
})();
