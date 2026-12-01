import { useId } from 'react';

import styles from './Field.module.css';

/**
 * Label + control + hint + error, wired together for assistive technology:
 * the label's htmlFor points at the control, and aria-describedby points at the hint and
 * the error so a screen reader reads them when the control gets focus.
 *
 * The control is passed as a render function receiving the props it must spread:
 *   <Field label="Email" error={errors.email}>
 *     {(props) => <input type="email" {...props} />}
 *   </Field>
 */
export function Field({ label, hint, error, required = false, className = '', children }) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined;

  return (
    <div className={`${styles.field} ${className}`}>
      <label htmlFor={id} className={styles.label}>
        {label}
        {required && <span aria-hidden="true"> *</span>}
      </label>
      {hint && (
        <p id={hintId} className={styles.hint}>
          {hint}
        </p>
      )}
      {children({
        id,
        'aria-describedby': describedBy,
        'aria-invalid': error ? true : undefined,
        required: required || undefined,
      })}
      {error && (
        <p id={errorId} className={styles.error}>
          <span aria-hidden="true">⚠ </span>
          {error}
        </p>
      )}
    </div>
  );
}
