import { SEVERITY_LABELS, severityTone } from '../utils/status.js';
import { Badge } from './Badge.jsx';
import styles from './FindingCard.module.css';

/** One clause the engine found: what it says, why it matters, and the proof. */
export function FindingCard({ finding }) {
  return (
    <article className={`${styles.card} ${styles[finding.severity] ?? ''}`}>
      <header className={styles.header}>
        <h4 className={styles.title}>{finding.title}</h4>
        <Badge tone={severityTone(finding.severity)}>
          {SEVERITY_LABELS[finding.severity] ?? finding.severity}
        </Badge>
      </header>
      <p className={styles.meta}>
        {finding.category_label}
        {finding.value && (
          <>
            {' · '}
            <strong className={styles.value}>{finding.value}</strong>
          </>
        )}
      </p>
      <p>{finding.explanation}</p>
      <p className={styles.advice}>
        <strong>What to do: </strong>
        {finding.advice}
      </p>
      {finding.evidence.length > 0 && (
        <details className={styles.evidence}>
          <summary>Show where the policy says this ({finding.confidence} confidence)</summary>
          {finding.evidence.map((item) => (
            <blockquote key={`${item.page}-${item.quote}`} className={styles.quote}>
              <p>“{item.quote}”</p>
              <footer>Page {item.page}</footer>
            </blockquote>
          ))}
        </details>
      )}
    </article>
  );
}
