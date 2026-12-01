import styles from './MoneyInput.module.css';

/**
 * A rupee amount input. It keeps the TEXT the person typed (so "12,50,000" stays as typed)
 * and leaves the conversion to paise to `rupeesToPaise` when the form is submitted.
 * type="text" + inputMode="decimal" shows a number keypad on phones without the quirks of
 * type="number" (which silently empties invalid input and changes value on scroll).
 */
export function MoneyInput({ value, onChange, ...rest }) {
  return (
    <div className={styles.wrapper}>
      <span className={styles.prefix} aria-hidden="true">
        ₹
      </span>
      <input
        type="text"
        inputMode="decimal"
        autoComplete="off"
        className={styles.input}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        {...rest}
      />
    </div>
  );
}
