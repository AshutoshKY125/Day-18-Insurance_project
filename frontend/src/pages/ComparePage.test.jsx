import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { compareProducts } from '../api/catalogue.js';
import { healthProduct } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { ComparePage } from './ComparePage.jsx';

vi.mock('../api/catalogue.js', () => ({ compareProducts: vi.fn() }));

describe('ComparePage', () => {
  it('marks the best value with text, not only colour', async () => {
    compareProducts.mockResolvedValue({
      category: 'health',
      products: [
        { ...healthProduct, slug: 'a', name: 'Plan A' },
        { ...healthProduct, slug: 'b', name: 'Plan B' },
      ],
      rows: [
        {
          key: 'copay',
          label: 'Co-payment',
          help: 'Your share of each bill',
          values: ['None', '20%'],
          best: [0],
        },
      ],
    });
    renderPage(<ComparePage />, { route: '/policies/compare?slugs=a,b' });

    expect(compareProducts).toHaveBeenCalledWith(['a', 'b'], expect.anything());
    const row = (await screen.findByRole('rowheader', { name: /co-payment/i })).closest('tr');
    const cells = within(row).getAllByRole('cell');
    expect(cells[0]).toHaveTextContent('Best: None');
    expect(cells[1]).toHaveTextContent('20%');
    expect(cells[1]).not.toHaveTextContent('Best');
  });
});
