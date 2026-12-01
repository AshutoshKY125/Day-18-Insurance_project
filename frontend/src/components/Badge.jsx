import styles from './Badge.module.css';

/** A small status pill. The text is the signal; `tone` only adds colour. */
export function Badge({ tone = 'neutral', children, className = '' }) {
  return <span className={`${styles.badge} ${styles[tone]} ${className}`}>{children}</span>;
}
