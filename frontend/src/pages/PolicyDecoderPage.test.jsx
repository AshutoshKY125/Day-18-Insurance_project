import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { analysePolicy } from '../api/analyzer.js';
import { analysisReport } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { PolicyDecoderPage } from './PolicyDecoderPage.jsx';

vi.mock('../api/analyzer.js', () => ({ analysePolicy: vi.fn(), downloadOriginal: vi.fn() }));

// applyAccept: false lets us "choose" a file the accept attribute would hide, like a user
// who switches the file dialog to "All files".
const options = { userEventOptions: { applyAccept: false } };

describe('PolicyDecoderPage', () => {
  it('rejects a file that is not really a PDF before uploading it', async () => {
    const { user } = renderPage(<PolicyDecoderPage />, options);
    const fake = new File(['just some text'], 'policy.pdf', { type: 'application/pdf' });
    await user.upload(screen.getByLabelText(/policy pdf/i), fake);

    expect(await screen.findByText(/not a pdf/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /decode policy/i }));
    expect(analysePolicy).not.toHaveBeenCalled();
  });

  it('uploads a PDF and shows the findings dashboard', async () => {
    analysePolicy.mockResolvedValue(analysisReport);
    const { user } = renderPage(<PolicyDecoderPage />, options);
    const pdf = new File(['%PDF-1.4 minimal'], 'health-policy.pdf', { type: 'application/pdf' });

    await user.upload(screen.getByLabelText(/policy pdf/i), pdf);
    await user.click(screen.getByLabelText('Health'));
    await user.click(screen.getByRole('button', { name: /decode policy/i }));

    expect(analysePolicy).toHaveBeenCalledWith(pdf, 'health', { keepOriginal: false });
    expect(screen.queryByLabelText(/keep a copy/i)).not.toBeInTheDocument(); // guests: never
    expect(
      await screen.findByRole('heading', { name: '2 clauses need your attention' }),
    ).toBeInTheDocument();
    const counts = screen.getByRole('list', { name: /findings by severity/i });
    expect(within(counts).getByText('High risk').previousSibling).toHaveTextContent('1');
    expect(screen.getByText('Pre-existing disease waiting period')).toBeInTheDocument();
  });

  it('filters findings by severity', async () => {
    analysePolicy.mockResolvedValue(analysisReport);
    const { user } = renderPage(<PolicyDecoderPage />, options);
    await user.upload(
      screen.getByLabelText(/policy pdf/i),
      new File(['%PDF-1.7'], 'p.pdf', { type: 'application/pdf' }),
    );
    await user.click(screen.getByRole('button', { name: /decode policy/i }));
    await screen.findByText('Co-payment');

    await user.click(screen.getByRole('button', { name: /in your favour \(1\)/i }));
    expect(screen.getByRole('button', { name: /in your favour \(1\)/i })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    expect(screen.queryByText('Co-payment')).not.toBeInTheDocument();
    expect(screen.getByText('Restoration benefit')).toBeInTheDocument();
  });

  it('lets a logged-in user keep a copy of the PDF and download it', async () => {
    analysePolicy.mockResolvedValue({
      ...analysisReport,
      id: 'a1',
      saved: true,
      original_kept: true,
    });
    const { user } = renderPage(<PolicyDecoderPage />, { ...options, auth: 'authenticated' });
    const pdf = new File(['%PDF-1.7'], 'p.pdf', { type: 'application/pdf' });
    await user.upload(screen.getByLabelText(/policy pdf/i), pdf);
    await user.click(screen.getByLabelText(/keep a copy of the pdf/i));
    await user.click(screen.getByRole('button', { name: /decode policy/i }));

    expect(analysePolicy).toHaveBeenCalledWith(pdf, 'auto', { keepOriginal: true });
    expect(await screen.findByText(/with a copy of the pdf/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /download the pdf/i })).toBeInTheDocument();
  });

  it('says so when the copy could not be kept', async () => {
    analysePolicy.mockResolvedValue({ ...analysisReport, id: 'a1', saved: true });
    const { user } = renderPage(<PolicyDecoderPage />, { ...options, auth: 'authenticated' });
    await user.upload(
      screen.getByLabelText(/policy pdf/i),
      new File(['%PDF-1.7'], 'p.pdf', { type: 'application/pdf' }),
    );
    await user.click(screen.getByLabelText(/keep a copy of the pdf/i));
    await user.click(screen.getByRole('button', { name: /decode policy/i }));
    expect(await screen.findByText(/could not be kept right now/i)).toBeInTheDocument();
  });
});
