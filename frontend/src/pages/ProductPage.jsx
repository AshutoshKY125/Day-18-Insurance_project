import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import { getProduct, quoteProduct } from '../api/catalogue.js';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { PolicyQA } from '../components/PolicyQA.jsx';
import { QuoteForm } from '../components/QuoteForm.jsx';
import { QuoteSummary } from '../components/QuoteSummary.jsx';
import { useApi } from '../hooks/useApi.js';
import { defaultQuoteInputs } from '../utils/catalogue.js';
import { formatInr } from '../utils/money.js';
import styles from './ProductPage.module.css';

export function ProductPage() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const product = useApi((signal) => getProduct(slug, { signal }), [slug]);
  const [quote, setQuote] = useState(null); // { inputs, result }
  const [quoteError, setQuoteError] = useState(null);
  const [quoting, setQuoting] = useState(false);

  async function handleQuote(inputs) {
    setQuoting(true);
    setQuoteError(null);
    try {
      setQuote({ inputs, result: await quoteProduct(slug, inputs) });
    } catch (err) {
      setQuote(null);
      setQuoteError(err);
    } finally {
      setQuoting(false);
    }
  }

  if (product.loading) return <Loading label="Loading policy…" />;
  if (product.error) {
    return (
      <>
        <PageHeader title="Policy not available" />
        <ErrorMessage
          error={product.error}
          onRetry={product.error.status === 404 ? null : product.reload}
        />
        <p>
          <Link to="/policies">← Back to all policies</Link>
        </p>
      </>
    );
  }

  const p = product.data;
  return (
    <>
      <p className={styles.back}>
        <Link to={`/policies?category=${p.category}`}>← {p.category_label}</Link>
      </p>
      <PageHeader title={p.name} lead={`${p.insurer.name} · ${p.plan_type_label}`} />

      <div className={styles.layout}>
        <div className={styles.details}>
          <Card as="section" aria-labelledby="about-title">
            <h2 id="about-title">About this policy</h2>
            <p>{p.description}</p>
            <ul className={styles.facts}>
              <li>
                <strong>{p.insurer.claim_settlement_ratio}</strong> of claims paid by{' '}
                {p.insurer.short_name}
              </li>
              <li>
                <strong>
                  <span aria-hidden="true">★ </span>
                  {p.rating.toFixed(1)}
                </strong>{' '}
                customer rating (out of 5)
              </li>
              <li>
                From <strong>{formatInr(p.indicative_premium_paise, { whole: true })}</strong> a
                year
              </li>
            </ul>
          </Card>

          <Card as="section" aria-labelledby="features-title">
            <h2 id="features-title">What&apos;s covered, in plain words</h2>
            <dl className={styles.features}>
              {p.feature_list.map((f) => (
                <div key={f.key} className={styles.feature}>
                  <dt>{f.label}</dt>
                  <dd>
                    <strong>{f.display}</strong>
                    {f.help && <span className={styles.help}>{f.help}</span>}
                  </dd>
                </div>
              ))}
            </dl>
          </Card>

          <PolicyQA productSlug={p.slug} />
        </div>

        <Card as="section" aria-labelledby="quote-title" className={styles.quote}>
          <h2 id="quote-title">Get your price</h2>
          <QuoteForm
            product={p}
            initial={quote?.inputs ?? defaultQuoteInputs(p)}
            onQuote={handleQuote}
            busy={quoting}
          />
          <div aria-live="polite" className={styles.quoteResult}>
            <ErrorMessage error={quoteError} title="Could not price this" />
            {quote && (
              <>
                <QuoteSummary
                  lines={quote.result.lines}
                  gstPaise={quote.result.gst_paise}
                  gstRateBps={quote.result.gst_rate_bps}
                  totalDisplay={quote.result.total_premium_display}
                  validUntil={quote.result.valid_until}
                  caption="Your price"
                />
                <Button
                  onClick={() => navigate(`/buy/${p.slug}`, { state: { inputs: quote.inputs } })}
                >
                  Buy this policy
                </Button>
              </>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}
