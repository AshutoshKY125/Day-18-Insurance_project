import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { getProduct, quoteProduct } from '../api/catalogue.js';
import { ApiError } from '../api/client.js';
import { healthProduct, healthQuote } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { ProductPage } from './ProductPage.jsx';

vi.mock('../api/catalogue.js', () => ({ getProduct: vi.fn(), quoteProduct: vi.fn() }));

const termProduct = {
  ...healthProduct,
  slug: 'raksha-term',
  name: 'Raksha Term',
  category: 'term_life',
  category_label: 'Term life insurance',
  plan_type: 'level_term',
  quote_hints: {
    min_cover_paise: 2_500_000_000,
    max_cover_paise: 50_000_000_000,
    min_entry_age: 18,
    max_entry_age: 65,
    max_maturity_age: 85,
    available_addons: [],
  },
};

function setup(product) {
  getProduct.mockResolvedValue(product);
  return renderPage(<ProductPage />, {
    route: `/policies/${product.slug}`,
    path: '/policies/:slug',
    extraRoutes: { '/buy/:slug': <p>Checkout</p> },
  });
}

describe('ProductPage', () => {
  it('prices the product with valid default inputs, then goes to checkout', async () => {
    quoteProduct.mockResolvedValue(healthQuote);
    const { user } = setup(healthProduct);

    await user.click(await screen.findByRole('button', { name: /get my price/i }));
    const [slug, inputs] = quoteProduct.mock.calls[0];
    expect(slug).toBe(healthProduct.slug);
    expect(inputs).toEqual({
      category: 'health',
      eldest_member_age: 30,
      adults: 1,
      children: 0,
      // The middle of the whole-lakh options between Rs 3 lakh and Rs 1 crore.
      sum_insured_paise: 20 * 100_000 * 100,
    });

    expect(await screen.findByText('Total per year')).toBeInTheDocument();
    expect(screen.getByText('Exempt')).toBeInTheDocument(); // individual health: no GST
    await user.click(screen.getByRole('button', { name: /buy this policy/i }));
    expect(screen.getByText('Checkout')).toBeInTheDocument();
  });

  it('checks term limits locally before asking the server', async () => {
    const { user } = setup(termProduct);
    const years = await screen.findByLabelText(/years of cover/i);
    await user.clear(years);
    await user.type(years, '50'); // 30 + 50 = 80 is fine...
    await user.clear(screen.getByLabelText(/your age/i));
    await user.type(screen.getByLabelText(/your age/i), '40'); // ...but 40 + 50 > 85
    await user.click(screen.getByRole('button', { name: /get my price/i }));

    expect(screen.getByText(/cover must end by age 85/i)).toBeInTheDocument();
    expect(quoteProduct).not.toHaveBeenCalled();
  });

  it("shows the catalogue's own reason when a quote is refused", async () => {
    quoteProduct.mockRejectedValue(
      new ApiError({ status: 422, code: 'AGE_NOT_ELIGIBLE', message: 'Entry age is 18 to 65.' }),
    );
    const { user } = setup(healthProduct);
    await user.click(await screen.findByRole('button', { name: /get my price/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Entry age is 18 to 65.');
  });
});
