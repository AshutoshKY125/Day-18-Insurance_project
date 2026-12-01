import { useDocumentTitle } from '../hooks/useDocumentTitle.js';
import { Card } from './Card.jsx';
import styles from './AuthLayout.module.css';

/** A narrow, centred card for the login and sign-up forms. */
export function AuthLayout({ title, lead, children, footer }) {
  useDocumentTitle(title);
  return (
    <div className={styles.wrapper}>
      <Card as="section" aria-labelledby="auth-title">
        <h1 id="auth-title" className={styles.title}>
          {title}
        </h1>
        {lead && <p className={styles.lead}>{lead}</p>}
        {children}
      </Card>
      {footer && <p className={styles.footer}>{footer}</p>}
    </div>
  );
}
