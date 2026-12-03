import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';

import { useAuth } from '../context/useAuth.js';
import { ThemeToggle } from './ThemeToggle.jsx';
import styles from './Header.module.css';

const FEATURES = [
  { to: '/policies', label: 'Policies' },
  { to: '/smart-search', label: 'Smart search' },
  { to: '/vehicle-check', label: 'Vehicle check' },
  { to: '/policy-decoder', label: 'Policy decoder' },
  { to: '/planner', label: 'Cover planner' },
];

const ACCOUNT_LINKS = [
  { to: '/orders', label: 'My orders' },
  { to: '/claims', label: 'My claims' },
  { to: '/kyc', label: 'Identity (KYC)' },
  { to: '/inbox', label: 'Inbox' },
  { to: '/account', label: 'Account' },
];

/** Site header: brand, main navigation and the login/account area. */
export function Header() {
  const { status, user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const accountMenu = useRef(null);

  // Close the mobile menu and the account menu whenever the page changes.
  useEffect(() => {
    setMenuOpen(false);
    if (accountMenu.current) accountMenu.current.open = false;
  }, [pathname]);

  // A <details> menu stays open until toggled; also close it on an outside click or Escape.
  useEffect(() => {
    function close(event) {
      const menu = accountMenu.current;
      if (!menu?.open) return;
      if (event.type === 'keydown' ? event.key === 'Escape' : !menu.contains(event.target)) {
        menu.open = false;
        if (event.type === 'keydown') menu.querySelector('summary')?.focus();
      }
    }
    document.addEventListener('click', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('click', close);
      document.removeEventListener('keydown', close);
    };
  }, []);

  const firstName = user?.full_name?.split(' ')[0] || 'Account';

  const navClass = ({ isActive }) => (isActive ? `${styles.link} ${styles.active}` : styles.link);

  async function handleLogout() {
    await logout();
    navigate('/');
  }

  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <Link to="/" className={styles.brand}>
          <span className={styles.logo} aria-hidden="true">
            ✓
          </span>
          InsureWise
        </Link>

        <button
          type="button"
          className={styles.menuButton}
          aria-expanded={menuOpen}
          aria-controls="site-nav"
          onClick={() => setMenuOpen((open) => !open)}
        >
          <span aria-hidden="true">{menuOpen ? '✕' : '☰'}</span>
          <span className={styles.menuLabel}>Menu</span>
        </button>

        <ThemeToggle className={styles.themeToggle} />

        <nav
          id="site-nav"
          aria-label="Main"
          className={`${styles.nav} ${menuOpen ? styles.open : ''}`}
        >
          <ul className={styles.list}>
            {FEATURES.map((item) => (
              <li key={item.to}>
                <NavLink to={item.to} className={navClass}>
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>

          <ul className={`${styles.list} ${styles.account}`}>
            {status === 'authenticated' ? (
              <>
                {user?.role === 'admin' && (
                  <li>
                    <NavLink to="/admin" className={navClass}>
                      Admin
                    </NavLink>
                  </li>
                )}
                <li>
                  {/* <details> gives an accessible, keyboard-operable disclosure without JS. */}
                  <details ref={accountMenu} className={styles.accountMenu}>
                    <summary className={styles.summary}>
                      <span className={styles.avatar} aria-hidden="true">
                        {firstName.charAt(0).toUpperCase()}
                      </span>
                      {firstName}
                      <span className="visually-hidden"> account menu</span>
                    </summary>
                    <ul className={styles.dropdown}>
                      {ACCOUNT_LINKS.map((item) => (
                        <li key={item.to}>
                          <NavLink to={item.to} className={navClass}>
                            {item.label}
                          </NavLink>
                        </li>
                      ))}
                      <li>
                        <button type="button" className={styles.linkButton} onClick={handleLogout}>
                          Log out<span className="visually-hidden"> {user?.full_name}</span>
                        </button>
                      </li>
                    </ul>
                  </details>
                </li>
              </>
            ) : (
              <>
                <li>
                  <NavLink to="/login" className={navClass}>
                    Log in
                  </NavLink>
                </li>
                <li>
                  <Link to="/register" className={styles.cta}>
                    Sign up
                  </Link>
                </li>
              </>
            )}
          </ul>
        </nav>
      </div>
    </header>
  );
}
