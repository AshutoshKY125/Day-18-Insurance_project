import { useEffect, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';

import { useAuth } from '../context/useAuth.js';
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
  { to: '/inbox', label: 'Inbox' },
  { to: '/account', label: 'Account' },
];

/** Site header: brand, main navigation and the login/account area. */
export function Header() {
  const { status, user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();

  // Close the mobile menu whenever the page changes.
  useEffect(() => setMenuOpen(false), [pathname]);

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
