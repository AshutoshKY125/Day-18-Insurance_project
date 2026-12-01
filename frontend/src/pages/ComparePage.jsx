import { Link, useSearchParams } from 'react-router-dom';

import { compareProducts } from '../api/catalogue.js';
import { Button } from '../components/Button.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatInr } from '../utils/money.js';
import styles from './ComparePage.module.css';

export function ComparePage() {
  const [params] = useSearchParams();
  const slugs = (params.get('slugs') ?? '').split(',').filter(Boolean);
  const key = slugs.join(',');
  const { data, error, loading, reload } = useApi(
    (signal) => compareProducts(slugs, { signal }),
    [key],
  );

  return (
    <>
      <PageHeader
        title="Compare policies"
        lead="Side by side, in plain words. ★ marks the best value in each row."
        actions={
          <Button
            to={data ? `/policies?category=${data.category}` : '/policies'}
            variant="secondary"
          >
            ← Back to policies
          </Button>
        }
      />
      {loading && <Loading label="Comparing…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && (
        // A wide table scrolls inside its own region on small screens, never the whole page.
        // tabIndex lets keyboard users focus the region and scroll it with arrow keys.
        <div className={styles.scroller} role="region" aria-label="Comparison table" tabIndex={0}>
          <table className={styles.table}>
            <caption className="visually-hidden">
              Comparison of {data.products.map((p) => p.name).join(', ')}
            </caption>
            <thead>
              <tr>
                <td />
                {data.products.map((p) => (
                  <th key={p.slug} scope="col" className={styles.productHead}>
                    <span className={styles.insurer}>{p.insurer.short_name}</span>
                    <Link to={`/policies/${p.slug}`}>{p.name}</Link>
                    <span className={styles.price}>
                      from {formatInr(p.indicative_premium_paise, { whole: true })} a year
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row) => (
                <tr key={row.key}>
                  <th scope="row" className={styles.rowHead}>
                    {row.label}
                    {row.help && <span className={styles.help}>{row.help}</span>}
                  </th>
                  {row.values.map((value, i) => {
                    const best = row.best.includes(i);
                    return (
                      <td key={data.products[i].slug} className={best ? styles.best : undefined}>
                        {best && (
                          <>
                            <span aria-hidden="true">★ </span>
                            <span className="visually-hidden">Best: </span>
                          </>
                        )}
                        {value}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
