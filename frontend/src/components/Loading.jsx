import styles from './Loading.module.css';

/** A spinner with text. role="status" makes screen readers announce the label. */
export function Loading({ label = 'Loading…' }) {
  return (
    <div className={styles.loading} role="status">
      <span className={styles.spinner} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
