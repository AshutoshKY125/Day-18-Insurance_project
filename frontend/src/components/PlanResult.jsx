import { Link } from 'react-router-dom';

import { formatDateTime } from '../utils/dates.js';
import { Alert } from './Alert.jsx';
import { Badge } from './Badge.jsx';
import { Card } from './Card.jsx';
import styles from './PlanResult.module.css';

/** A coverage plan from coverage-advisor, laid out from "most important" down. */
export function PlanResult({ plan }) {
  const { life, health, motor, emergency_fund: fund, suggestions } = plan;

  return (
    <div className={styles.plan}>
      <Card as="section" aria-labelledby="plan-headline">
        <h2 id="plan-headline">{plan.headline}</h2>
        {plan.priorities.length > 0 && (
          <>
            <h3>Your priorities, in order</h3>
            <ol className={styles.priorities}>
              {plan.priorities.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ol>
          </>
        )}
      </Card>

      <div className={styles.grid}>
        <Card as="section" aria-labelledby="plan-life">
          <h3 id="plan-life">Term life insurance</h3>
          {life.needed ? (
            <>
              <p className={styles.big}>{life.recommended_display}</p>
              {life.term_years && <p>For {life.term_years} years.</p>}
            </>
          ) : (
            <p className={styles.big}>Not needed right now</p>
          )}
          {life.calculation.length > 0 && (
            <details className={styles.details}>
              <summary>How we worked this out</summary>
              <table className={styles.table}>
                <caption className="visually-hidden">Life cover calculation</caption>
                <tbody>
                  {life.calculation.map((line) => (
                    <tr key={line.label}>
                      <th scope="row">{line.label}</th>
                      <td>{line.display}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {life.rule_of_thumb && <p className={styles.muted}>{life.rule_of_thumb}</p>}
            </details>
          )}
          {life.above_insurer_limit && (
            <Alert tone="warning">
              This is more than one insurer usually offers online. You may need to split it across
              two policies.
            </Alert>
          )}
          <Reasons items={life.reasons} />
        </Card>

        <Card as="section" aria-labelledby="plan-health">
          <h3 id="plan-health">Health insurance</h3>
          <p className={styles.big}>{health.family_cover_display}</p>
          <p>
            Covers: {health.covers}. {health.structure}
          </p>
          {health.gap_paise > 0 ? (
            <p>
              <Badge tone="warning">Gap</Badge> You need about <strong>{health.gap_display}</strong>{' '}
              more than your own current cover.
            </p>
          ) : (
            <p>
              <Badge tone="success">Covered</Badge> Your own cover already meets this.
            </p>
          )}
          {health.parents_cover_display && (
            <p>
              Separate policy for your parents: <strong>{health.parents_cover_display}</strong>
            </p>
          )}
          <Reasons items={health.reasons} />
        </Card>

        <Card as="section" aria-labelledby="plan-fund">
          <h3 id="plan-fund">Emergency fund</h3>
          <p className={styles.big}>{fund.target_display}</p>
          <p>
            <Badge tone={fund.on_track ? 'success' : 'warning'}>
              {fund.on_track ? 'On track' : 'Build this up'}
            </Badge>
          </p>
          <p>{fund.note}</p>
        </Card>

        {motor.length > 0 && (
          <Card as="section" aria-labelledby="plan-motor">
            <h3 id="plan-motor">Vehicle insurance</h3>
            {motor.map((m) => (
              <div key={m.vehicle} className={styles.motor}>
                <p>
                  <strong>{m.vehicle}</strong>: {m.recommended_plan}
                </p>
                {m.addons.length > 0 && <p>Worth adding: {m.addons.join(', ')}.</p>}
                <Reasons items={m.reasons} />
              </div>
            ))}
          </Card>
        )}
      </div>

      {plan.avoid.length > 0 && (
        <Card as="section" aria-labelledby="plan-avoid">
          <h3 id="plan-avoid">Things to avoid</h3>
          <ul>
            {plan.avoid.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </Card>
      )}

      <Card as="section" aria-labelledby="plan-products">
        <h3 id="plan-products">Policies that fit</h3>
        {suggestions.available ? (
          <div className={styles.grid}>
            <SuggestionList title="Term life" items={suggestions.life} />
            <SuggestionList title="Health" items={suggestions.health} />
          </div>
        ) : (
          <p>{suggestions.note ?? 'Product suggestions are unavailable right now.'}</p>
        )}
        {suggestions.available && suggestions.note && (
          <p className={styles.muted}>{suggestions.note}</p>
        )}
      </Card>

      <p className={styles.muted}>
        {plan.disclaimer} Assumptions {plan.assumptions_version} · {formatDateTime(plan.created_at)}
      </p>
    </div>
  );
}

function Reasons({ items }) {
  if (!items?.length) return null;
  return (
    <ul className={styles.reasons}>
      {items.map((r) => (
        <li key={r}>{r}</li>
      ))}
    </ul>
  );
}

function SuggestionList({ title, items }) {
  if (!items.length) return null;
  return (
    <div>
      <h4>{title}</h4>
      <ul className={styles.suggestions}>
        {items.map((p) => (
          <li key={p.slug}>
            <Link to={`/policies/${p.slug}`}>{p.name}</Link>
            <span className={styles.muted}>
              {' '}
              {p.insurer_name} · claims paid {p.claim_settlement_ratio} · about{' '}
              {p.annual_premium_display}/year
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
