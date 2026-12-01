# InsureWise frontend

React 18 single-page app (Vite, JavaScript, CSS Modules, React Router). It talks **only** to
the api-gateway (`VITE_API_BASE_URL`, default `http://localhost:8000/api/v1`).
Design decisions: [ADR 0013](../docs/adr/0013-frontend-architecture.md) · study guide:
[chapter 07](../docs/study/07-frontend.md).

## Pages

| URL                                                      | Page                                            | Login                       |
| -------------------------------------------------------- | ----------------------------------------------- | --------------------------- |
| `/`                                                      | Home                                            | –                           |
| `/vehicle-check?number=…`                                | Vehicle insurance status                        | –                           |
| `/policy-decoder`                                        | Upload a policy PDF, see hidden clauses         | optional (saves the report) |
| `/policy-decoder/history`, `/policy-decoder/reports/:id` | Saved reports                                   | yes                         |
| `/planner`                                               | "How much cover do I need?" 4-step wizard       | optional (saves the plan)   |
| `/planner/plans`, `/planner/plans/:id`                   | Saved plans                                     | yes                         |
| `/policies?category=…`                                   | Browse, filter, pick 2–4 to compare             | –                           |
| `/policies/:slug`                                        | Product details + live quote                    | –                           |
| `/policies/compare?slugs=a,b`                            | Side-by-side comparison                         | –                           |
| `/buy/:slug`                                             | Checkout (policyholder, nominee, vehicle)       | yes                         |
| `/orders`, `/orders/:id`                                 | Orders, mock payment, cancel / free-look refund | yes                         |
| `/inbox`                                                 | Emails we "sent" you                            | yes                         |
| `/account`                                               | Profile + links                                 | yes                         |
| `/login`, `/register`                                    | Authentication                                  | –                           |

## Run it (PowerShell)

```powershell
cd frontend
npm install
Copy-Item .env.example .env      # once; setup.ps1 does this for you
npm run dev                      # http://localhost:5173 (the gateway must be running)
```

`.\scripts\run-all.ps1` from the repo root starts the frontend together with every service.
Demo login: `demo@insurewise.in` / `Password@123`.

## Check it

```powershell
npm run lint            # ESLint, incl. accessibility rules (jsx-a11y); 0 warnings allowed
npm run format:check    # Prettier
npm test -- --run       # Vitest + React Testing Library (no backend needed)
npm run coverage        # the same, with a coverage report
npm run build           # production build into dist/
```

## Layout

```
src/
├── api/          client.js (the ONLY place that calls fetch) + one module per backend service
├── components/   reusable UI: Button, Field, Alert, Badge, Card, PaymentPanel, QuoteForm…
├── context/      login state: AuthProvider.jsx + useAuth.js
├── hooks/        useApi (load data safely), useDocumentTitle
├── pages/        one component per route
├── styles/       global.css: design tokens (colours, spacing) + element defaults
├── utils/        money (paise), dates (IST), validation, catalogue helpers…
└── test/         render helper and API-shaped fixtures for tests
```

Conventions: function components and hooks (the single exception is `ErrorBoundary`, which
React requires to be a class); one exported component per file with its own
`Name.module.css`; every API call goes through `src/api/client.js`.

## Known limitations

- Refresh token in `sessionStorage` (see ADR 0013 for the httpOnly-cookie upgrade path).
- The inbox shows the latest 50 messages (the endpoint is not paginated yet).
- The Vite dev server sends no Content-Security-Policy. The Docker image (nginx, see
  `Dockerfile` and `nginx/`) does: scripts and styles from this site only, API calls only to
  `API_ORIGIN`, no framing.

## Docker

`docker compose up --build -d` (repo root) builds this app with Node and serves `dist/` from
an unprivileged nginx on <http://localhost:5173>. `VITE_API_BASE_URL` is a build argument
(baked into the bundle); `API_ORIGIN` (the CSP's allowed API origin) is read at start-up.
