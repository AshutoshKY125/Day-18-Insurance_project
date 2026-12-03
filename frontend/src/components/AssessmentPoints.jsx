import { severityTone } from '../utils/status.js';
import { Badge } from './Badge.jsx';
import { CitationList } from './CitationList.jsx';
import styles from './AssessmentPoints.module.css';

const SEVERITY_WORDS = { high: 'High', medium: 'Medium', low: 'Low' };

/**
 * A titled list of AI points (reasons, doubts or risks), each with its evidence.
 *
 * @param {{ id: string, title: string, points: object[], empty: string,
 *   openDocument?: (documentId: string) => Promise<any> }} props
 */
export function AssessmentPoints({ id, title, points, empty, openDocument }) {
  return (
    <section aria-labelledby={id} className={styles.section}>
      <h3 id={id} className={styles.h3}>
        {title} <span className={styles.count}>({points.length})</span>
      </h3>
      {points.length === 0 ? (
        <p className={styles.empty}>{empty}</p>
      ) : (
        <ol className={styles.points}>
          {points.map((p, i) => (
            <li key={`${p.title}-${i}`} className={styles.point}>
              <p className={styles.title}>
                {p.severity && (
                  <Badge tone={severityTone(p.severity)}>{SEVERITY_WORDS[p.severity]}</Badge>
                )}{' '}
                <strong>{p.title}</strong>
              </p>
              <p className={styles.explanation}>{p.explanation}</p>
              <CitationList citations={p.citations} openDocument={openDocument} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
