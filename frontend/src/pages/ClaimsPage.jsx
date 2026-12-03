import { useState } from 'react';
import { Link } from 'react-router-dom';

import { listClaims } from '../api/claims.js';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate } from '../utils/dates.js';
import { claimTone } from '../utils/status.js';
import styles from './ClaimsPage.module.css';

export function ClaimsPage() {
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi((signal) => listClaims(page, { signal }), [page]);

  return (
    <>
      <PageHeader
        title="My claims"
        lead="Claim on a health or motor policy you bought here, and follow its progress."
        actions={<Button to="/claims/new">Make a claim</Button>}
      />
      {loading && !data && <Loading label="Loading your claims…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No claims yet">
          <p>
            When something happens, <Link to="/claims/new">start a claim</Link>: it takes a few
            minutes with your documents to hand.
          </p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <ul className={styles.list}>
            {data.items.map((c) => (
              <li key={c.id} className={styles.item}>
                <div className={styles.main}>
                  <Link to={`/claims/${c.id}`} className={styles.name}>
                    {c.claim_type_label}
                  </Link>
                  <p className={styles.meta}>
                    {c.claim_ref} · {c.product_name} · incident {formatDate(c.incident_date)}
                  </p>
                </div>
                <div className={styles.right}>
                  <Badge tone={claimTone(c.status)}>{c.status_label}</Badge>
                  <span className={styles.total}>{c.claimed_display}</span>
                </div>
              </li>
            ))}
          </ul>
          <Pagination
            page={data.page}
            pageSize={data.page_size}
            total={data.total}
            onChange={setPage}
          />
        </>
      )}
    </>
  );
}
