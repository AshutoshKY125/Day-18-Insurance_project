import styles from './Alert.module.css';

const ICONS = { info: 'ℹ', success: '✓', warning: '!', danger: '✕' };
const PREFIXES = { info: 'Note', success: 'Success', warning: 'Warning', danger: 'Error' };

/**
 * A message box. role="alert" (danger) interrupts a screen reader immediately;
 * role="status" (others) is announced politely when the reader is idle.
 */
export function Alert({ tone = 'info', title, children, className = '' }) {
  return (
    <div
      className={`${styles.alert} ${styles[tone]} ${className}`}
      role={tone === 'danger' ? 'alert' : 'status'}
    >
      <span className={styles.icon} aria-hidden="true">
        {ICONS[tone]}
      </span>
      <div className={styles.body}>
        <span className="visually-hidden">{PREFIXES[tone]}: </span>
        {title && <p className={styles.title}>{title}</p>}
        {children}
      </div>
    </div>
  );
}
