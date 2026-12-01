import { useDocumentTitle } from '../hooks/useDocumentTitle.js';
import styles from './PageHeader.module.css';

/**
 * The top of every page: one <h1> (exactly one per page helps screen-reader navigation),
 * a plain-language lead, optional actions, and the browser tab title.
 */
export function PageHeader({ title, lead, actions, tabTitle }) {
  useDocumentTitle(tabTitle ?? title);
  return (
    <div className={styles.header}>
      <div className={styles.text}>
        <h1>{title}</h1>
        {lead && <p className={styles.lead}>{lead}</p>}
      </div>
      {actions && <div className={styles.actions}>{actions}</div>}
    </div>
  );
}
