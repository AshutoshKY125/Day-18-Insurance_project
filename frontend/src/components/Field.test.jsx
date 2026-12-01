import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { Field } from './Field.jsx';

describe('Field', () => {
  it('connects label, hint and error to the input for screen readers', () => {
    render(
      <Field label="Email" hint="We never share it." error="Please enter a valid email." required>
        {(props) => <input {...props} />}
      </Field>,
    );
    const input = screen.getByLabelText(/email/i); // works only if the label is associated
    expect(input).toBeRequired();
    expect(input).toHaveAttribute('aria-invalid', 'true');
    // The ⚠ icon is aria-hidden, so it is (correctly) not part of the description.
    expect(input).toHaveAccessibleDescription('We never share it. Please enter a valid email.');
  });

  it('is not marked invalid without an error', () => {
    render(<Field label="Name">{(props) => <input {...props} />}</Field>);
    expect(screen.getByLabelText('Name')).not.toHaveAttribute('aria-invalid');
  });
});
