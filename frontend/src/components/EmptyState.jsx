import styles from './EmptyState.module.css';

/** What to show when a list has nothing in it: say why, and what to do next. */
export function EmptyState({ title, children }) {
  return (
    <div className={styles.empty}>
      <p className={styles.title}>{title}</p>
      {children}
    </div>
  );
}
