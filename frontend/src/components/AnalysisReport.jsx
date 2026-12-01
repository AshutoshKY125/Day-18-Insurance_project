import { useMemo, useState } from 'react';

import { formatDateTime } from '../utils/dates.js';
import { SEVERITY_LABELS, severityTone } from '../utils/status.js';
import { Alert } from './Alert.jsx';
import { Card } from './Card.jsx';
import { FindingCard } from './FindingCard.jsx';
import styles from './AnalysisReport.module.css';

const ORDER = ['high', 'medium', 'low', 'good'];

/** The "hidden clauses" dashboard: summary counts, filters, findings, and what's missing. */
export function AnalysisReport({ report }) {
  const [filter, setFilter] = useState('all');
  const counts = report.summary.counts;

  const findings = useMemo(() => {
    const sorted = [...report.findings].sort(
      (a, b) => ORDER.indexOf(a.severity) - ORDER.indexOf(b.severity),
    );
    return filter === 'all' ? sorted : sorted.filter((f) => f.severity === filter);
  }, [report.findings, filter]);

  return (
    <div className={styles.report}>
      <Card as="section" aria-labelledby="report-summary">
        <p className={styles.file}>
          {report.file_name} · {report.page_count} page{report.page_count === 1 ? '' : 's'} ·{' '}
          {report.policy_type} policy
        </p>
        <h2 id="report-summary">{report.summary.headline}</h2>

        <ul className={styles.counts} aria-label="Findings by severity">
          {ORDER.map((severity) => (
            <li key={severity} className={`${styles.count} ${styles[severityTone(severity)]}`}>
              <span className={styles.countNumber}>{counts[severity] ?? 0}</span>
              <span>{SEVERITY_LABELS[severity]}</span>
            </li>
          ))}
        </ul>

        {report.summary.top_concerns.length > 0 && (
          <>
            <h3>Read these first</h3>
            <ol>
              {report.summary.top_concerns.map((concern) => (
                <li key={concern}>{concern}</li>
              ))}
            </ol>
          </>
        )}
      </Card>

      <section aria-labelledby="findings-title">
        <div className={styles.findingsHeader}>
          <h3 id="findings-title">What we found ({report.findings.length})</h3>
          <div className={styles.filters} role="group" aria-label="Filter findings">
            {['all', ...ORDER].map((key) => (
              <button
                key={key}
                type="button"
                className={styles.filter}
                aria-pressed={filter === key}
                onClick={() => setFilter(key)}
              >
                {key === 'all' ? 'All' : SEVERITY_LABELS[key]}
                {key !== 'all' && ` (${counts[key] ?? 0})`}
              </button>
            ))}
          </div>
        </div>
        {findings.length === 0 ? (
          <p>No findings in this group.</p>
        ) : (
          <div className={styles.findings}>
            {findings.map((finding) => (
              <FindingCard key={finding.rule_id} finding={finding} />
            ))}
          </div>
        )}
      </section>

      {report.not_found.length > 0 && (
        <Card as="section" aria-labelledby="missing-title">
          <h3 id="missing-title">Not stated in this document ({report.not_found.length})</h3>
          <p className={styles.muted}>
            Every policy of this type should say something about these. Ask the insurer before you
            rely on the policy.
          </p>
          <ul className={styles.missing}>
            {report.not_found.map((item) => (
              <li key={item.rule_id}>
                <strong>{item.title}</strong>: {item.why_it_matters}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Alert tone="info">
        <p>{report.disclaimer}</p>
        <p className={styles.muted}>
          Analysed {formatDateTime(report.analysed_at)} in {report.processing_ms} ms · rules{' '}
          {report.ruleset_version}
        </p>
      </Alert>
    </div>
  );
}
