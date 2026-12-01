import { Link } from 'react-router-dom';

import styles from './Button.module.css';

/**
 * One button style for the whole app. Pass `to` to render a router link that LOOKS like a
 * button (navigation must be a link, actions must be a <button>: screen readers announce
 * them differently).
 *
 * @param {{ variant?: 'primary'|'secondary'|'ghost'|'danger', size?: 'md'|'sm',
 *   to?: string, busy?: boolean }} props
 */
export function Button({
  variant = 'primary',
  size = 'md',
  to,
  busy = false,
  className = '',
  children,
  type = 'button',
  disabled,
  ...rest
}) {
  const classes = [styles.button, styles[variant], styles[size], className].join(' ');
  if (to) {
    return (
      <Link to={to} className={classes} {...rest}>
        {children}
      </Link>
    );
  }
  return (
    <button
      type={type}
      className={classes}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy && <span className={styles.spinner} aria-hidden="true" />}
      {children}
    </button>
  );
}
