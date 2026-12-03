import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { RevealPersonalData } from './RevealPersonalData.jsx';

describe('RevealPersonalData', () => {
  it('shows masked data until a reason is given, then reveals it', async () => {
    const reveal = vi.fn().mockResolvedValue({ email: 'asha@example.in' });
    const user = userEvent.setup();
    render(
      <RevealPersonalData
        masked="a***@example.in"
        reveal={reveal}
        render={(d) => <strong>{d.email}</strong>}
      />,
    );
    expect(screen.getByText('a***@example.in')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Reveal' }));
    await user.type(screen.getByLabelText(/why do you need/i), 'too short');
    await user.click(screen.getByRole('button', { name: 'Show' }));
    expect(reveal).not.toHaveBeenCalled();
    expect(screen.getByText(/at least 10 characters/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/why do you need/i), ' - customer asked for a call');
    await user.click(screen.getByRole('button', { name: 'Show' }));
    expect(reveal).toHaveBeenCalledWith('too short - customer asked for a call');
    expect(await screen.findByText('asha@example.in')).toBeInTheDocument();
    expect(screen.getByText(/recorded in the access log/i)).toBeInTheDocument();
  });
});
