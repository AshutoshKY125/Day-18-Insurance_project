import { formatDateTime } from '../utils/dates.js';
import { ORDER_STATUS_LABELS } from '../utils/status.js';
import styles from './OrderTimeline.module.css';

/**
 * An audit trail (order or claim events), oldest first. `labels` maps status values to text.
 */
export function OrderTimeline({ history, labels = ORDER_STATUS_LABELS }) {
  return (
    <ol className={styles.timeline}>
      {history.map((item, i) => (
        <li key={`${item.at}-${i}`} className={styles.item}>
          <span className={styles.dot} aria-hidden="true" />
          <p className={styles.status}>{labels[item.status] ?? item.status}</p>
          {item.note && <p className={styles.note}>{item.note}</p>}
          <p className={styles.time}>
            <time dateTime={item.at}>{formatDateTime(item.at)}</time>
          </p>
        </li>
      ))}
    </ol>
  );
}
