import { NavLink } from 'react-router-dom';

import styles from './AdminNav.module.css';

const LINKS = [
  { to: '/admin', label: 'Dashboard', end: true },
  { to: '/admin/orders', label: 'Orders' },
  { to: '/admin/payments', label: 'Payments' },
  { to: '/admin/claims', label: 'Claims' },
  { to: '/admin/kyc', label: 'KYC' },
  { to: '/admin/access-log', label: 'Access log' },
];

/** Tabs shared by every back-office page. */
export function AdminNav() {
  return (
    <nav aria-label="Admin" className={styles.nav}>
      {LINKS.map((link) => (
        <NavLink
          key={link.to}
          to={link.to}
          end={link.end}
          className={({ isActive }) => (isActive ? `${styles.tab} ${styles.active}` : styles.tab)}
        >
          {link.label}
        </NavLink>
      ))}
    </nav>
  );
}
