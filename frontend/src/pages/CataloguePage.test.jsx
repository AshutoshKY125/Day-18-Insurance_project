import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { listCategories, listInsurers, listProducts } from '../api/catalogue.js';
import { healthProduct } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { CataloguePage } from './CataloguePage.jsx';

vi.mock('../api/catalogue.js', () => ({
  listCategories: vi.fn(),
  listInsurers: vi.fn(),
  listProducts: vi.fn(),
}));

const products = ['a', 'b', 'c', 'd', 'e'].map((x) => ({
  ...healthProduct,
  slug: `plan-${x}`,
  name: `Plan ${x.toUpperCase()}`,
}));

function setup(route = '/policies') {
  listCategories.mockResolvedValue([
    {
      key: 'health',
      label: 'Health insurance',
      description: 'Pays hospital bills.',
      plan_types: [],
      features: [],
      product_count: 5,
    },
  ]);
  listInsurers.mockResolvedValue([]);
  listProducts.mockResolvedValue({ items: products, total: 5, page: 1, page_size: 12 });
  return renderPage(<CataloguePage />, { route });
}

describe('CataloguePage', () => {
  it('keeps filters in the URL and asks the API with them', async () => {
    const { user } = setup('/policies?category=health&sort=rating');
    await screen.findByRole('link', { name: 'Plan A' });
    expect(listProducts).toHaveBeenLastCalledWith(
      expect.objectContaining({ category: 'health', sort: 'rating', page: 1 }),
      expect.anything(),
    );
    // Regression: the API's display string already ends in "/year"; don't add another.
    expect(document.body).not.toHaveTextContent('/year/year');
    expect(screen.getAllByText(/₹18,500/)[0]).toHaveTextContent('from ₹18,500 a year');

    await user.selectOptions(screen.getByLabelText('Sort by'), 'claim_ratio');
    expect(screen.getByTestId('location')).toHaveTextContent('sort=claim_ratio');
  });

  it('lets you compare 2 to 4 products', async () => {
    const { user } = setup();
    await screen.findByRole('link', { name: 'Plan A' });
    const box = (name) => screen.getByRole('checkbox', { name: `Compare ${name}` });

    await user.click(box('Plan A'));
    expect(screen.getByRole('button', { name: /pick at least 2/i })).toBeDisabled();

    await user.click(box('Plan B'));
    await user.click(box('Plan C'));
    await user.click(box('Plan D'));
    expect(box('Plan E')).toBeDisabled(); // the fifth is refused

    await user.click(screen.getByRole('button', { name: /compare now/i }));
    expect(screen.getByTestId('location')).toHaveTextContent(
      '/policies/compare?slugs=plan-a,plan-b,plan-c,plan-d',
    );
  });
});
