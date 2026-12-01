import { formatDate } from '../utils/dates.js';
import { vehicleTone } from '../utils/status.js';
import { Badge } from './Badge.jsx';
import { Button } from './Button.jsx';
import { Card } from './Card.jsx';
import styles from './VehicleResult.module.css';

/** The answer to "is this vehicle insured?", most important fact first. */
export function VehicleResult({ result }) {
  const { vehicle, policy } = result;
  const isBike = vehicle.vehicle_class === 'bike'; // the service sends "car" or "bike"
  const buyCategory = isBike ? 'motor_bike' : 'motor_car';
  const needsCover = ['expired', 'not_insured', 'expiring_soon'].includes(result.status);

  return (
    <Card as="section" aria-labelledby="vehicle-result-title" className={styles.result}>
      <div className={styles.top}>
        <h2 id="vehicle-result-title" className={styles.number}>
          {result.registration_number}
        </h2>
        <Badge tone={vehicleTone(result.status)}>{result.status_label}</Badge>
      </div>
      <p className={styles.message}>{result.message}</p>

      {result.days_remaining != null && (
        <p>
          <strong>{result.days_remaining}</strong> day{result.days_remaining === 1 ? '' : 's'} of
          cover left.
        </p>
      )}
      {result.days_since_expiry != null && (
        <p>
          Expired <strong>{result.days_since_expiry}</strong> day
          {result.days_since_expiry === 1 ? '' : 's'} ago.
        </p>
      )}
      {result.renewed && result.next_policy_start && (
        <p>Already renewed: the next policy starts on {formatDate(result.next_policy_start)}.</p>
      )}

      <div className={styles.columns}>
        <section aria-labelledby="vehicle-details">
          <h3 id="vehicle-details">Vehicle</h3>
          <dl className={styles.list}>
            <dt>Make and model</dt>
            <dd>
              {vehicle.make} {vehicle.model}
            </dd>
            <dt>Type</dt>
            <dd>
              {isBike ? 'Two-wheeler' : 'Car'}, {vehicle.fuel_type}
            </dd>
            <dt>Registered</dt>
            <dd>
              {vehicle.registration_year}, {vehicle.state}
              {vehicle.rto ? ` (RTO ${vehicle.rto})` : ''}
            </dd>
            <dt>Owner</dt>
            <dd>{vehicle.owner}</dd>
          </dl>
        </section>

        <section aria-labelledby="policy-details">
          <h3 id="policy-details">Policy</h3>
          {policy ? (
            <dl className={styles.list}>
              <dt>Insurer</dt>
              <dd>{policy.insurer}</dd>
              <dt>Cover type</dt>
              <dd>{policy.policy_type.replace(/_/g, ' ')}</dd>
              <dt>Policy number</dt>
              <dd>{policy.policy_number}</dd>
              <dt>Valid</dt>
              <dd>
                {formatDate(policy.valid_from)} to {formatDate(policy.valid_until)}
              </dd>
            </dl>
          ) : (
            <p>No policy on record for this vehicle.</p>
          )}
        </section>
      </div>

      {result.advice.length > 0 && (
        <section aria-labelledby="vehicle-advice" className={styles.advice}>
          <h3 id="vehicle-advice">What to do</h3>
          <ul>
            {result.advice.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      )}

      {needsCover && (
        <Button to={`/policies?category=${buyCategory}`}>
          Compare {isBike ? 'two-wheeler' : 'car'} insurance
        </Button>
      )}

      <p className={styles.disclaimer}>
        Checked on {formatDate(result.checked_on)}. {result.disclaimer}
      </p>
    </Card>
  );
}
