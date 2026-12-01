import { Button } from '../components/Button.jsx';
import { PageHeader } from '../components/PageHeader.jsx';

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Page not found" lead="The link may be old, or the address mistyped." />
      <Button to="/">Go to the home page</Button>
    </>
  );
}
