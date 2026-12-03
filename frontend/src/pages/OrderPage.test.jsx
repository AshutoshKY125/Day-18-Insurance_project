import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import {
  cancelOrder,
  confirmPayment,
  downloadPolicyDocument,
  getOrder,
  listPaymentMethods,
  retryPayment,
} from '../api/orders.js';
import { order } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { OrderPage } from './OrderPage.jsx';

vi.mock('../api/orders.js', () => ({
  getOrder: vi.fn(),
  confirmPayment: vi.fn(),
  listPaymentMethods: vi.fn(),
  retryPayment: vi.fn(),
  cancelOrder: vi.fn(),
  downloadPolicyDocument: vi.fn(),
}));

const METHODS = [
  { id: 'upi_test_success', label: 'UPI (test)', outcome: 'succeeds' },
  { id: 'card_test_declined', label: 'Card (test)', outcome: 'fails: card_declined' },
];

const issued = order({
  status: 'issued',
  status_label: 'Policy issued',
  next_action: 'Nothing to do.',
  policy: {
    number: 'IW/HLT/2026/000042',
    cover_start: '2026-12-01',
    cover_end: '2027-11-30',
    free_look_until: '2026-12-31',
  },
});

function setup(first) {
  getOrder.mockResolvedValueOnce(first);
  listPaymentMethods.mockResolvedValue(METHODS);
  return renderPage(<OrderPage />, {
    route: `/orders/${first.id}`,
    path: '/orders/:orderId',
    auth: 'authenticated',
  });
}

describe('OrderPage', () => {
  it('pays, then waits for the webhook to issue the policy', async () => {
    const { user } = setup(order());
    // The order is updated asynchronously (webhook), so the first poll still says pending.
    getOrder.mockResolvedValueOnce(order()).mockResolvedValue(issued);
    confirmPayment.mockResolvedValue({ id: 'pi_123', status: 'succeeded', failure_code: null });

    await user.click(await screen.findByLabelText(/UPI \(test\)/));
    await user.click(screen.getByRole('button', { name: /pay ₹20,000.00/i }));

    expect(confirmPayment).toHaveBeenCalledWith('pi_123', 'upi_test_success');
    expect(
      await screen.findByText('IW/HLT/2026/000042', {}, { timeout: 4000 }),
    ).toBeInTheDocument();
    expect(screen.getByText(/you're covered/i)).toBeInTheDocument();
  });

  it('offers a retry after a failed payment', async () => {
    const failed = order({
      status: 'payment_failed',
      status_label: 'Payment failed',
      can_retry_payment: true,
    });
    const { user } = setup(failed);
    retryPayment.mockResolvedValue(order({ payment: { intent_id: 'pi_456', attempts: 2 } }));

    await user.click(await screen.findByRole('button', { name: 'Try again' }));
    expect(retryPayment).toHaveBeenCalledWith(failed.id);
    expect(await screen.findByRole('button', { name: /pay ₹20,000.00/i })).toBeInTheDocument();
  });

  it('asks before cancelling an issued policy for a refund', async () => {
    const { user } = setup(issued);
    cancelOrder.mockResolvedValue(
      order({
        status: 'refunded',
        status_label: 'Refunded',
        can_cancel: false,
        refunded_paise: 1_945_000,
      }),
    );

    await user.click(await screen.findByRole('button', { name: /cancel for a refund/i }));
    expect(cancelOrder).not.toHaveBeenCalled(); // one click is not enough for money
    expect(screen.getByText(/minus a small charge/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /yes, cancel and refund/i }));

    expect(cancelOrder).toHaveBeenCalledWith(issued.id);
    expect(await screen.findByText(/₹19,450.00 has been refunded/)).toBeInTheDocument();
  });

  it('downloads the policy document of an issued policy', async () => {
    const { user } = setup(issued);
    downloadPolicyDocument.mockResolvedValue({
      blob: new Blob(['%PDF']),
      fileName: 'IW-HLT-2026-000042.pdf',
    });
    URL.createObjectURL = vi.fn(() => 'blob:policy');
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    await user.click(await screen.findByRole('button', { name: /download policy document/i }));
    expect(downloadPolicyDocument).toHaveBeenCalledWith(issued.id);
    expect(URL.createObjectURL).toHaveBeenCalled();
    expect(click).toHaveBeenCalledOnce();
    click.mockRestore();
  });

  it('shows why a download failed', async () => {
    const { user } = setup(issued);
    downloadPolicyDocument.mockRejectedValue(
      Object.assign(new Error('Storage is down.'), { status: 503 }),
    );
    await user.click(await screen.findByRole('button', { name: /download policy document/i }));
    expect(await screen.findByText(/could not download the policy document/i)).toBeInTheDocument();
  });
});
