import { Link } from 'react-router-dom';

import { formatInr } from '../utils/money.js';
import styles from './ProductCard.module.css';

/** A product in the catalogue list, with an optional "add to compare" checkbox. */
export function ProductCard({ product, selected, onToggleCompare, compareDisabled }) {
  const headingId = `product-${product.slug}`;
  return (
    <article className={styles.card} aria-labelledby={headingId}>
      <p className={styles.insurer}>
        {product.insurer.short_name}
        <span className={styles.csr}>Claims paid: {product.insurer.claim_settlement_ratio}</span>
      </p>
      <h3 id={headingId} className={styles.name}>
        <Link to={`/policies/${product.slug}`} className={styles.link}>
          {product.name}
        </Link>
      </h3>
      <p className={styles.type}>{product.plan_type_label}</p>

      <p className={styles.price}>
        {/* Formatted from the paise NUMBER, so the wording is ours (the API's display
            string already ends in "/year"). */}
        <span className={styles.from}>from</span>{' '}
        {formatInr(product.indicative_premium_paise, { whole: true })}
        <span className={styles.per}> a year</span>
      </p>
      <p className={styles.rating}>
        <span aria-hidden="true">★</span> {product.rating.toFixed(1)}
        <span className="visually-hidden"> out of 5</span>
      </p>

      <ul className={styles.highlights}>
        {product.highlights.slice(0, 3).map((h) => (
          <li key={h}>{h}</li>
        ))}
      </ul>

      {onToggleCompare && (
        <label className={styles.compare}>
          <input
            type="checkbox"
            checked={selected}
            disabled={compareDisabled && !selected}
            onChange={() => onToggleCompare(product)}
          />
          Compare
          <span className="visually-hidden"> {product.name}</span>
        </label>
      )}
    </article>
  );
}
