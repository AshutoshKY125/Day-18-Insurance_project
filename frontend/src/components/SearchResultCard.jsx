import { Link } from 'react-router-dom';

import { formatInr } from '../utils/money.js';
import { Badge } from './Badge.jsx';
import { Card } from './Card.jsx';
import styles from './SearchResultCard.module.css';

/** One smart-search result: what matched, what did not, and the brochure lines that prove it. */
export function SearchResultCard({ result }) {
  const titleId = `result-${result.product_slug}`;
  return (
    <Card as="article" aria-labelledby={titleId} className={styles.card}>
      <header className={styles.header}>
        <div>
          <h3 id={titleId} className={styles.title}>
            <Link to={`/policies/${result.product_slug}`}>{result.product_name}</Link>
          </h3>
          <p className={styles.meta}>
            {result.insurer_name} · from{' '}
            {formatInr(result.indicative_premium_paise, { whole: true })} a year
          </p>
        </div>
        {result.required > 0 && (
          <Badge tone={result.full_match ? 'success' : 'warning'}>
            {result.full_match
              ? 'Meets all your needs'
              : `Meets ${result.matched} of ${result.required}`}
          </Badge>
        )}
      </header>

      {result.summary && <p className={styles.summary}>{result.summary}</p>}

      <h4 className={styles.subtitle}>Why this policy matches</h4>
      <ul className={styles.reasons}>
        {result.reasons.map((reason) => (
          <li key={reason.key}>
            <span className={reason.met ? styles.met : styles.unmet}>
              <span aria-hidden="true">{reason.met ? '✓ ' : '✗ '}</span>
              <span className={styles.srOnly}>{reason.met ? 'Met: ' : 'Not met: '}</span>
              {reason.label}
            </span>
            {reason.evidence.map((line) => (
              <blockquote key={line.n} className={styles.quote}>
                &ldquo;{line.text}&rdquo;
                <cite className={styles.cite}>
                  Brochure, {line.section}, line {line.n}
                </cite>
              </blockquote>
            ))}
          </li>
        ))}
      </ul>
    </Card>
  );
}
