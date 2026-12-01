import { Link } from 'react-router-dom';

import { Card } from '../components/Card.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useAuth } from '../context/useAuth.js';
import { formatDate } from '../utils/dates.js';
import styles from './AccountPage.module.css';

const LINKS = [
  { to: '/orders', title: 'Orders and policies', text: 'Pay, track and cancel.' },
  { to: '/inbox', title: 'Inbox', text: 'Policy documents and receipts.' },
  { to: '/policy-decoder/history', title: 'Policy reports', text: 'Decoded policy PDFs.' },
  { to: '/planner/plans', title: 'Cover plans', text: 'Your saved planner results.' },
];

export function AccountPage() {
  const { user } = useAuth();
  return (
    <>
      <PageHeader title={`Hello, ${user.full_name.split(' ')[0]}`} tabTitle="Account" />
      <div className={styles.layout}>
        <Card as="section" aria-labelledby="profile-title">
          <h2 id="profile-title">Your details</h2>
          <dl className={styles.details}>
            <dt>Name</dt>
            <dd>{user.full_name}</dd>
            <dt>Email</dt>
            <dd>{user.email}</dd>
            <dt>Mobile</dt>
            <dd>{user.phone ?? 'Not given'}</dd>
            <dt>Member since</dt>
            <dd>{formatDate(user.created_at)}</dd>
          </dl>
        </Card>
        <nav aria-label="Your account">
          <ul className={styles.links}>
            {LINKS.map((l) => (
              <li key={l.to}>
                <Link to={l.to} className={styles.link}>
                  <span className={styles.linkTitle}>{l.title}</span>
                  <span className={styles.linkText}>{l.text}</span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </>
  );
}
