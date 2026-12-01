import { formatDateTime } from '../utils/dates.js';
import { formatInr } from '../utils/money.js';
import styles from './QuoteSummary.module.css';

/**
 * A price breakdown, line by line. Works for a fresh quote (catalogue QuoteResponse) and
 * for an order's stored price (order-service PriceOut): both carry `lines`.
 */
export function QuoteSummary({
  lines,
  gstPaise,
  gstRateBps,
  totalDisplay,
  validUntil,
  caption = 'Price breakdown',
}) {
  return (
    <div className={styles.summary}>
      <table className={styles.table}>
        <caption className={styles.caption}>{caption}</caption>
        <tbody>
          {lines.map((line) => (
            <tr key={line.label}>
              <th scope="row">{line.label}</th>
              <td>{line.amount_display}</td>
            </tr>
          ))}
          {gstPaise === 0 && gstRateBps === 0 && (
            <tr>
              <th scope="row">GST</th>
              <td>Exempt</td>
            </tr>
          )}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">Total per year</th>
            <td>{totalDisplay}</td>
          </tr>
        </tfoot>
      </table>
      {gstPaise > 0 && <p className={styles.note}>Includes {formatInr(gstPaise)} GST.</p>}
      {validUntil && <p className={styles.note}>Price valid until {formatDateTime(validUntil)}.</p>}
    </div>
  );
}
