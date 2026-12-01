import styles from './Card.module.css';

/**
 * A surface that groups related content. `as` picks the element: use "section" (with a
 * heading inside) or "article" when the card is a landmark or a self-contained item.
 */
export function Card({ as: Element = 'div', className = '', children, ...rest }) {
  return (
    <Element className={`${styles.card} ${className}`} {...rest}>
      {children}
    </Element>
  );
}
