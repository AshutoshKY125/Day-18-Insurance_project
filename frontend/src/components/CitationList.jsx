import { DownloadButton } from './DownloadButton.jsx';
import styles from './CitationList.module.css';

function sourceLabel(c) {
  if (c.source === 'document') return `${c.document_label ?? 'Document'} · page ${c.page ?? '?'}`;
  if (c.source === 'policy') return `Policy wording · line ${c.line ?? '?'}`;
  if (c.source === 'claim_form') return `Claim form · ${(c.field ?? '').replaceAll('_', ' ')}`;
  return `System check · ${(c.field ?? '').replaceAll('_', ' ')}`;
}

/**
 * The evidence behind one AI point. Each quote says where it comes from and whether the
 * server FOUND it there ("verified"); a quote that could not be found is clearly marked,
 * because the officer must not trust it without checking.
 *
 * @param {{ citations: object[], openDocument?: (documentId: string) => Promise<any> }} props
 */
export function CitationList({ citations, openDocument }) {
  if (!citations.length) return null;
  return (
    <ul className={styles.list} aria-label="Evidence">
      {citations.map((c, i) => (
        <li
          key={`${c.source}-${i}`}
          className={`${styles.item} ${c.verified ? styles.verified : styles.unverified}`}
        >
          <div className={styles.head}>
            <span className={styles.source}>{sourceLabel(c)}</span>
            <span className={styles.status}>
              {c.verified ? '✓ Found in source' : '⚠ Not found in source: check manually'}
            </span>
          </div>
          <blockquote className={styles.quote}>“{c.quote}”</blockquote>
          {c.source === 'document' && c.document_id && openDocument && (
            <DownloadButton size="sm" variant="ghost" download={() => openDocument(c.document_id)}>
              Open document
            </DownloadButton>
          )}
        </li>
      ))}
    </ul>
  );
}
