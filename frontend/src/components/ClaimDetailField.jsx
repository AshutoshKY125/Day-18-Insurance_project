import { Field } from './Field.jsx';

/**
 * One claim-form field drawn from the server's field spec (GET /claims/requirements), so
 * the form and the server's validation always agree on labels, options and lengths.
 *
 * @param {{ spec: {key: string, label: string, kind: string, required: boolean,
 *   hint: string, options: {value: string, label: string}[], max_length: number},
 *   value: string, error?: string, onChange: (value: string) => void }} props
 */
export function ClaimDetailField({ spec, value, error, onChange }) {
  const common = (props) => ({
    ...props,
    value: value ?? '',
    required: spec.required,
    onChange: (event) => onChange(event.target.value),
  });

  return (
    <Field label={spec.label} hint={spec.hint || undefined} error={error} required={spec.required}>
      {(props) => {
        if (spec.kind === 'select') {
          return (
            <select {...common(props)}>
              <option value="">Choose…</option>
              {spec.options.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          );
        }
        if (spec.kind === 'textarea') {
          return <textarea rows={4} maxLength={spec.max_length} {...common(props)} />;
        }
        if (spec.kind === 'date') {
          return <input type="date" {...common(props)} />;
        }
        return <input type="text" maxLength={spec.max_length} {...common(props)} />;
      }}
    </Field>
  );
}
