import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { getProduct, quoteProduct } from '../api/catalogue.js';
import { ApiError } from '../api/client.js';
import { createOrder } from '../api/orders.js';
import { healthProduct, healthQuote, order } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { CheckoutPage } from './CheckoutPage.jsx';

vi.mock('../api/catalogue.js', () => ({ getProduct: vi.fn(), quoteProduct: vi.fn() }));
vi.mock('../api/orders.js', () => ({ createOrder: vi.fn() }));

const inputs = {
  category: 'health',
  eldest_member_age: 40,
  adults: 1,
  children: 0,
  sum_insured_paise: 100_000_000,
};

function setup() {
  getProduct.mockResolvedValue(healthProduct);
  quoteProduct.mockResolvedValue(healthQuote);
  return renderPage(<CheckoutPage />, {
    route: { pathname: `/buy/${healthProduct.slug}`, state: { inputs } },
    path: '/buy/:slug',
    auth: 'authenticated',
    extraRoutes: { '/orders/:orderId': <p>Order page</p> },
  });
}

async function fillAndSubmit(user) {
  const dob = screen.getByLabelText(/date of birth/i);
  if (!dob.value) await user.type(dob, '1994-05-17');
  await user.click(screen.getByRole('button', { name: /continue to payment/i }));
}

describe('CheckoutPage', () => {
  it('re-prices on arrival and prefills the logged-in user', async () => {
    setup();
    expect(await screen.findByText('Total per year')).toBeInTheDocument();
    expect(quoteProduct).toHaveBeenCalledWith(healthProduct.slug, inputs, expect.anything());
    expect(screen.getByLabelText(/full name/i)).toHaveValue('Asha Rao');
    expect(screen.getByLabelText(/mobile/i)).toHaveValue('9876543210');
  });

  it('reuses the Idempotency-Key after a network error, but not after a rejection', async () => {
    const { user } = setup();
    await screen.findByText('Total per year');

    // 1st try: the connection drops. Did the server create the order? We can't know.
    createOrder.mockRejectedValueOnce(
      new ApiError({ status: 0, code: 'NETWORK_ERROR', message: 'Cannot reach InsureWise.' }),
    );
    await fillAndSubmit(user);
    expect(await screen.findByText(/safe to try again/i)).toBeInTheDocument();

    // 2nd try: a definite "no" from the server (nothing was created).
    createOrder.mockRejectedValueOnce(
      new ApiError({ status: 422, code: 'COVER_OUT_OF_RANGE', message: 'Cover out of range.' }),
    );
    await fillAndSubmit(user);
    expect(await screen.findByText('Cover out of range.')).toBeInTheDocument();

    // 3rd try: success, and we land on the order page.
    createOrder.mockResolvedValueOnce(order());
    await fillAndSubmit(user);
    expect(await screen.findByText('Order page')).toBeInTheDocument();

    const keys = createOrder.mock.calls.map(([, key]) => key);
    expect(keys[1]).toBe(keys[0]); // same purchase attempt -> same key -> no duplicate order
    expect(keys[2]).not.toBe(keys[1]); // after a rejection, a new attempt gets a new key

    const body = createOrder.mock.calls[0][0];
    expect(body).toEqual({
      product_slug: healthProduct.slug,
      quote: inputs,
      proposer: { full_name: 'Asha Rao', date_of_birth: '1994-05-17', phone: '9876543210' },
    });
    expect(body).not.toHaveProperty('total_premium_paise'); // the price is never sent
  });

  it('offers to re-price when the date of birth contradicts the quote', async () => {
    const { user } = setup();
    await screen.findByText('Total per year');
    await user.type(screen.getByLabelText(/date of birth/i), '1970-01-01'); // older than 40

    expect(screen.getByText(/price needs updating/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /continue to payment/i })).toBeDisabled();

    await user.click(screen.getByRole('button', { name: /update my price/i }));
    const lastInputs = quoteProduct.mock.calls.at(-1)[1];
    expect(lastInputs.eldest_member_age).toBeGreaterThanOrEqual(56);
  });

  it('asks for a quote first when opened without one', () => {
    renderPage(<CheckoutPage />, { route: '/buy/x', path: '/buy/:slug', auth: 'authenticated' });
    expect(screen.getByText(/get a price first/i)).toBeInTheDocument();
    expect(getProduct).not.toHaveBeenCalled(); // nothing to buy, so nothing to fetch
  });
});
