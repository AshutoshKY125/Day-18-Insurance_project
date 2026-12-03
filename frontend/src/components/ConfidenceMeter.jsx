import styles from './ConfidenceMeter.module.css';

/**
 * The AI's confidence as a labelled bar. The number is always shown as text too, so the
 * colour band (high / medium / low) is never the only signal.
 */
export function ConfidenceMeter({ value }) {
  const band = value >= 80 ? 'high' : value >= 55 ? 'medium' : 'low';
  const words = { high: 'High', medium: 'Medium', low: 'Low' }[band];
  return (
    <div className={styles.meter}>
      <div className={styles.labelRow}>
        <span>Confidence</span>
        <strong>
          {value}% <span className={styles.band}>({words})</span>
        </strong>
      </div>
      <div
        className={styles.track}
        role="meter"
        aria-label="AI confidence"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        aria-valuetext={`${value}%, ${words.toLowerCase()}`}
      >
        <div className={`${styles.fill} ${styles[band]}`} style={{ width: `${value}%` }} />
      </div>
    </div>
  );
}
