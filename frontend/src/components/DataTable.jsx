import styles from './DataTable.module.css';

/**
 * An accessible, horizontally scrollable table.
 *
 * @param {{ caption: string, columns: { key: string, label: string, align?: 'right',
 *   render?: (row: object) => any }[], rows: object[], rowKey: (row: object) => string }} props
 */
export function DataTable({ caption, columns, rows, rowKey }) {
  return (
    // tabIndex lets keyboard users scroll a wide table; the label names the region.
    <div className={styles.wrap} tabIndex={0} role="region" aria-label={caption}>
      <table className={styles.table}>
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={c.align === 'right' ? styles.right : ''}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((c) => (
                <td key={c.key} className={c.align === 'right' ? styles.right : ''}>
                  {c.render ? c.render(row) : row[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
