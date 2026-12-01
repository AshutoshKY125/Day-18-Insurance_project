import { useEffect, useRef } from 'react';
import { Outlet, useLocation } from 'react-router-dom';

import { ErrorBoundary } from './ErrorBoundary.jsx';
import { Footer } from './Footer.jsx';
import { Header } from './Header.jsx';
import styles from './Layout.module.css';

/**
 * The frame around every page. <Outlet /> is where React Router renders the current page.
 *
 * In a single-page app the browser doesn't reload on navigation, so a keyboard or screen
 * reader user would stay "stuck" on the link they clicked. Moving focus to <main> after
 * each navigation recreates what a real page load does.
 */
export function Layout() {
  const mainRef = useRef(null);
  const { pathname } = useLocation();
  const firstRender = useRef(true);

  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    mainRef.current?.focus();
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <div className={styles.shell}>
      <a href="#main" className={styles.skipLink}>
        Skip to main content
      </a>
      <Header />
      <main id="main" ref={mainRef} tabIndex={-1} className={styles.main}>
        <ErrorBoundary key={pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
      <Footer />
    </div>
  );
}
