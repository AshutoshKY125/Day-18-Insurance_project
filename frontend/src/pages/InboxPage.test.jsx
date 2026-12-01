import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { getMessage, listInbox } from '../api/notifications.js';
import { renderPage } from '../test/render.jsx';
import { InboxPage } from './InboxPage.jsx';

vi.mock('../api/notifications.js', () => ({ listInbox: vi.fn(), getMessage: vi.fn() }));

const item = {
  id: 'n1',
  template: 'policy_issued',
  subject: 'Your policy IW/HLT/2026/000042 is ready',
  preview: 'Hello Asha, your policy is issued.',
  created_at: '2026-12-01T06:00:00Z',
};

describe('InboxPage', () => {
  it('opens a message as plain text, never as HTML', async () => {
    listInbox.mockResolvedValue({ items: [item] });
    getMessage.mockResolvedValue({
      ...item,
      body_text: 'Hello <b>Asha</b>,\nyour policy is issued.',
    });
    const { user } = renderPage(<InboxPage />, { auth: 'authenticated' });

    await user.click(await screen.findByRole('button', { name: /your policy iw\/hlt/i }));
    const body = await screen.findByText(/your policy is issued\./, { selector: 'pre' });
    expect(body.textContent).toContain('<b>Asha</b>'); // shown literally, not rendered as bold
    expect(body.querySelector('b')).toBeNull();
  });

  it('explains an empty inbox', async () => {
    listInbox.mockResolvedValue({ items: [] });
    renderPage(<InboxPage />, { auth: 'authenticated' });
    expect(await screen.findByText(/no messages yet/i)).toBeInTheDocument();
  });
});
