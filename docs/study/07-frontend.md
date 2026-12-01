# Phase 07 — The React frontend

**You will learn:** what a single-page app is; React components, props, state and hooks;
JSX; client-side routing; React Context; controlled forms; CSS Modules and design tokens;
Vite and build-time environment variables; one API client for a whole app (timeouts,
`AbortController`, error normalisation, single-flight token refresh); where to keep login
tokens in a browser and why; exact money arithmetic in JavaScript; accessibility (labels,
ARIA, focus management, colour as a signal); idempotency keys from the browser; polling an
eventually-consistent backend; error boundaries; testing UIs the way users use them (React
Testing Library, user-event, jsdom, mocking, contract tests); checking a responsive layout
by measuring it instead of eyeballing it.

**Prerequisites:** [Chapter 02](02-auth-and-gateway.md) (JWT, refresh-token rotation, CORS,
the gateway), [Chapter 06](06-orders-payments-notifications.md) (idempotency keys, XSS,
the buy flow).

**Files covered:** everything under `frontend/` (config, `src/api`, `src/context`,
`src/hooks`, `src/utils`, `src/components`, `src/pages`, `src/test`), `scripts/test-all.ps1`
(Prettier check), `docs/adr/0013-frontend-architecture.md`.

---

## The big picture

```mermaid
flowchart LR
    U([Browser]) -->|loads once| V[Vite dev server :5173<br/>index.html + JS bundle]
    U -->|every click: fetch JSON| G[api-gateway :8000]
    subgraph SPA [React app in the browser]
      R[React Router] --> P[Page component]
      P --> H[useApi hook]
      H --> C[api/client.js]
      A[AuthProvider<br/>login state] -.-> P
      C -.reads token.-> T[tokens.js<br/>memory + sessionStorage]
    end
    C --> G
```

> **Primer — Single-page application (SPA)**
> A traditional website sends a new HTML page for every click. An SPA sends **one** HTML page
> and a JavaScript bundle once. After that, JavaScript draws every "page" itself and only
> fetches **data** (JSON) from the server. Navigation feels instant and the backend stays a
> pure API (our nine services). The costs: the browser must handle routing, focus and page
> titles itself (a real page load did that for free), and search engines see less content.

---

## Part A — Tooling and configuration

### `frontend/package.json`

**Purpose.** Declares the app, its exact dependency versions and the scripts.

- `"type": "module"`: `.js` files use `import`/`export` (ES modules), not `require`.
- **Exact versions** (`"react": "18.3.1"`, no `^`): the same rule as our pinned Python
  requirements. `package-lock.json` additionally pins every *transitive* dependency.
- Three runtime dependencies only: `react`, `react-dom`, `react-router-dom`. Everything else
  is a dev dependency (tools that never ship to the browser).
- Scripts: `dev` (Vite dev server), `build`, `lint` (ESLint with `--max-warnings 0`, so a
  warning fails CI), `format:check` (Prettier), `test` (Vitest), `coverage`.

> **Primer — npm, node_modules and the lock file**
> npm is Python's pip for JavaScript. `npm install` reads `package.json`, downloads packages
> into `node_modules/` (git-ignored, like `.venv/`), and records the exact resolved tree in
> `package-lock.json` (committed, like a fully pinned requirements file). npm 11 also refuses
> to run packages' install scripts until you approve them: that's why it printed a warning
> about `esbuild`. The build works without that script, so we left it unapproved.

### `vite.config.js`

```js
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true, // fail loudly instead of silently moving to 5174 (CORS allows 5173 only)
  },
```
- `strictPort`: if 5173 is taken, Vite normally picks 5174. Our gateway's CORS list allows
  only 5173, so the app would load and then fail every request with a confusing CORS error.
  Failing at start-up is clearer.
- The `test` block configures Vitest in the same file, so tests resolve imports exactly as
  the app does: `environment: 'jsdom'` (a simulated browser), a setup file,
  `restoreMocks`/`clearMocks` (no mock leaks between tests) and the coverage settings.

> **Primer — Vite**
> A dev server and bundler. In development it serves your source files almost as they are,
> using the browser's native ES modules, and swaps changed modules in place without a page
> reload (**hot module replacement**, HMR). `npm run build` bundles and minifies everything
> into `dist/` for production. It replaces older, slower tools such as Create React App and Webpack.

### `.env.example` and `import.meta.env`

```
VITE_API_BASE_URL=http://localhost:8000/api/v1
```
Vite exposes only variables starting with `VITE_`, as `import.meta.env.VITE_…`, and it bakes
them into the JavaScript **at build time**. So **a frontend can't keep secrets**: anything in
the bundle can be read by anyone who opens DevTools. The gateway URL is not a secret. A
Docker deployment (Phase 8) passes a different value at build time.

### `eslint.config.js` and `.prettierrc.json`

ESLint 9 "flat config": an array of config objects applied in order.
- `react.configs.flat.recommended` + `jsx-runtime`: React rules, and no need to
  `import React` in every file (React 17+ JSX transform).
- `jsxA11y.flatConfigs.recommended`: **accessibility linting**. For example, a `<label>` must
  be associated with a control, an `onClick` on a `<div>` needs keyboard support, and an
  `<img>` needs `alt`. These are bugs we can't afford to leave to memory.
- `react-hooks` rules: hooks must be called unconditionally, and effect dependencies must be listed.
- `react-refresh/only-export-components`: a component file should export only components,
  or Vite's hot reload falls back to a full reload. That's why validators live in
  `utils/validation.js` and not inside `RegisterPage.jsx`.
- Three deliberate adjustments, each with a reason in a comment: `eqeqeq` allows
  `x != null` (the idiomatic "null or undefined" test); `label-has-associated-control` gets
  `depth: 3` (a label whose text is inside `<span><strong>` *is* labelled); and
  `no-noninteractive-tabindex` allows `role="region"`, because a scrollable table must be
  focusable for keyboard users.
- `eslint-config-prettier` goes **last**: it turns off formatting rules so ESLint (bugs) and
  Prettier (formatting) never fight. Python equivalent: `ruff check` vs `ruff format`.

### `index.html`

The only HTML page. `<html lang="en-IN">` tells screen readers which pronunciation to use.
`<meta name="viewport">` makes phones render at device width instead of a zoomed-out desktop
page. `<div id="root">` is where React draws. `<noscript>` is for the rare visitor without JavaScript.

---

## Part B — React in five primers

> **Primer — Components and JSX**
> A React component is a function that returns a description of UI:
> ```jsx
> export function Badge({ tone = 'neutral', children }) {
>   return <span className={`${styles.badge} ${styles[tone]}`}>{children}</span>;
> }
> ```
> The HTML-like syntax is **JSX**; Vite compiles it to `React.createElement(...)` calls.
> `{ }` embeds a JavaScript expression. `className` replaces `class` (a reserved word in JS).
> **Props** are the function's arguments (`tone`, and `children` = whatever is nested inside
> `<Badge>…</Badge>`). Components compose: a page is components made of components.

> **Primer — State and re-rendering**
> `const [email, setEmail] = useState('')` gives a component memory between renders. Calling
> `setEmail('a@b.in')` asks React to **re-run the function** with the new value and update
> the screen where the output changed. You never edit the DOM yourself: you change state, and
> React works out the DOM changes. State updates are asynchronous, and the new value is visible on
> the next render, not on the next line.

> **Primer — Effects (`useEffect`)**
> Rendering must be a pure calculation. Anything that talks to the outside world (fetching,
> timers, focusing an element, setting `document.title`) goes in `useEffect(() => {...},
> [deps])`, which runs **after** React has updated the screen, and again whenever a value in
> `deps` changes. The function it returns is the **cleanup**, run before the next effect and
> on unmount: that's where we abort requests and clear listeners. In development,
> `<StrictMode>` deliberately runs every effect twice (mount, cleanup, mount) to expose
> effects that aren't cleaned up properly. Ours had to survive that (Part D).

> **Primer — Controlled forms**
> `<input value={email} onChange={(e) => setEmail(e.target.value)} />` makes React state the
> single source of truth for the field (a **controlled input**). Validation, formatting
> (upper-casing a registration number as you type) and conditional fields are then plain
> JavaScript on state.

> **Primer — React Context**
> Passing the logged-in user through ten layers of props is tedious ("prop drilling").
> Context lets a provider high in the tree (`<AuthProvider>`) offer a value that any
> component below can read with `useContext`. Use it for truly global, slowly changing state
> (who is logged in, theme). Not for data a single page needs.

### `src/main.jsx` and `src/App.jsx`

```jsx
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
```
The nesting order matters: the router must wrap everything that uses links, and auth must
wrap everything that asks "who is logged in?".

`App.jsx` is the route table, the frontend twin of the gateway's `routing.py`:
```jsx
<Route element={<Layout />}>
  <Route index element={<HomePage />} />
  <Route path="vehicle-check" element={<VehicleCheckPage />} />
  ...
  <Route path="buy/:slug" element={auth(<CheckoutPage />)} />
```
`<Layout>` is a **layout route**: header and footer render once, and the matching page appears
where `Layout` puts `<Outlet />`. `:slug` is a URL parameter, read in the page with
`useParams()`. `auth(...)` wraps login-only pages in `<RequireAuth>`.

> **Primer — Client-side routing**
> React Router listens to the URL. `<Link to="/orders">` changes the address with the History
> API **without** asking the server for a new page, and the matching component renders. A
> deep link such as `/orders/123` still works on reload because the dev server (and nginx in
> Phase 8) serves `index.html` for every path, and the router then picks the page.

---

## Part C — The API layer (`src/api/`)

### `api/client.js`: the only place that calls `fetch`

**Purpose.** Every rule about talking to the backend is implemented once: base URL, bearer
token, JSON encoding, timeouts, cancellation, error normalisation, `Retry-After`, and token
refresh. CLAUDE.md §7 makes this a rule ("All API calls go through `src/api/client.js`").

**`ApiError`.** Whatever goes wrong (server error envelope, offline, timeout, HTML error page
from a proxy), the UI receives one shape: `status`, `code`, `message`, `details`,
`requestId`, `retryAfter`. Two helpers:
- `fieldErrors()` turns FastAPI's `{"loc": ["body","proposer","phone"], "msg": …}` into
  `{"proposer.phone": "…"}` for forms.
- `isAmbiguous` is true for status 0 (no response) or 5xx: *the request may have reached the
  server, and we don't know the outcome*. The checkout uses it (Part F).

**Timeouts and cancellation.**
```js
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const forwardAbort = () => controller.abort();
  signal?.addEventListener('abort', forwardAbort);
```
> **Primer — `AbortController`**
> `fetch` has no timeout option, and it waits for as long as the OS allows. An `AbortController`
> produces a `signal`. Pass it to `fetch`, call `abort()`, and the request is cancelled with an
> `AbortError`. We combine two reasons to cancel in one controller: **our timeout** (15 s
> default, 60 s for PDF analysis) and **the caller's signal** (a page that unmounts cancels
> its requests, so a slow response can't update a page you have left). This is the browser
> twin of CLAUDE.md's "never call another service without a timeout".

**Single-flight refresh.**
```js
export function refreshSession() {
  if (!refreshInFlight) {
    refreshInFlight = doRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}
```
Recall from Chapter 02: auth-service **rotates** the refresh token on every use and treats a
reused one as theft, revoking the whole session. Now imagine the access token expires while
the order page fires three requests. All three get 401, and with a naive client all three
would refresh with the *same* refresh token. The second and third look exactly like a thief
replaying a stolen token, and the user is logged out. Storing the **promise** of the
refresh in a module variable makes every caller wait for the one refresh in flight. (The
test `refreshes ONCE for concurrent 401s` holds the refresh open with a hand-made promise
so both requests pile up behind it.)

```js
    const canRefresh =
      error instanceof ApiError &&
      error.status === 401 &&
      auth &&
      !path.startsWith('/auth/') &&
      getRefreshToken() !== null;
    if (!canRefresh) throw error;
    await refreshSession(); // throws (and logs out) if the session is really over
    return send(path, options); // retry exactly once with the new access token
```
Retry **once**, never in a loop, and never for `/auth/*` itself: a wrong password is a 401
too, and refreshing wouldn't help. If the refresh fails with a 4xx the session is really
over: tokens are cleared and the auth context becomes "guest". A *network* failure during
refresh keeps the session, because being offline for a second isn't being logged out.

### `api/tokens.js`: where the tokens live

> **Primer — Storing tokens in a browser**
>
> | Where | Survives reload? | Readable by injected script (XSS)? |
> |---|---|---|
> | JavaScript variable (memory) | no | only while the page is open |
> | `sessionStorage` | yes, until the tab closes | yes |
> | `localStorage` | yes, forever | yes |
> | `httpOnly` cookie | yes | **no** (but needs CSRF protection) |
>
> We keep the **access token** (15 min) in memory only and the **refresh token** in
> `sessionStorage`, so a reload doesn't log you out and closing the tab does. The
> production-grade upgrade is an httpOnly cookie, which needs gateway changes (cookie
> handling, CSRF tokens, credentialed CORS). ADR 0013 records it.

Every storage call is wrapped in `try/catch`: browsers in strict privacy modes can throw on
`sessionStorage` access, and the app must still work (you'd just be logged out on reload).

### `api/auth.js`, `catalogue.js`, `vehicles.js`, `analyzer.js`, `advisor.js`, `orders.js`, `notifications.js`

One small module per backend service, mirroring the gateway's route table. Points worth noticing:
- `encodeURIComponent(slug)` on every path parameter. Without it, a "registration number" of
  `../internal/x` would change the path. (The gateway rejects such paths anyway: defence in depth.)
- `vehicles.js` sends `auth: false`: a public lookup should not reveal who is asking.
- `analyzer.js` builds `FormData` (multipart upload). The client deliberately does **not** set
  `Content-Type` for it, because the browser must add the multipart *boundary* itself.
- `orders.createOrder(body, idempotencyKey)` puts the key in the `Idempotency-Key` header,
  which the gateway's CORS config already allows (Chapter 02).

---

## Part D — Login state (`src/context/`)

### `authContext.js`, `useAuth.js`, `AuthProvider.jsx`

Three files instead of one, so that each `.jsx` file exports only a component (hot reload).
`useAuth()` throws a clear error if used outside the provider: a mistake that would otherwise
show up as a confusing `null`.

```jsx
  const [state, setState] = useState(() => ({
    status: getRefreshToken() ? 'loading' : 'guest',
    user: null,
  }));
```
Three statuses, not two. With a saved refresh token we don't yet know whether the session is
valid, so status is `loading` while it's checked. If we started as "guest", `RequireAuth`
would redirect a logged-in user to /login for a split second on every reload.

```jsx
    refreshSession()
      .then(() => authApi.me())
      .then((user) => active && setState({ status: 'authenticated', user }))
```
**Resuming a session after reload:** refresh token → new token pair → `/auth/me` → done.
Under `<StrictMode>` this effect runs twice in development. Without single-flight that would
send two refreshes with the same token and trigger reuse detection, logging the user out on
every page load in development. A real bug that StrictMode exists to expose, and single-flight solves.

`logout()` clears local state **first**, then asks the server to revoke the refresh token,
ignoring failures. The user is logged out immediately even if the network is down.

---

## Part E — Hooks and utilities

### `hooks/useApi.js`

```js
  useEffect(() => {
    const controller = new AbortController();
    setState((s) => ({ ...s, loading: true, error: null }));
    loaderRef
      .current(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, error: null, loading: false });
      })
```
Every page that loads data needs the same three things done right: cancel when unmounting or
when inputs change, ignore a stale slow response arriving after a newer one (the
**race condition** of Chapter 06, in the browser), and expose `loading`/`error`/`data`
consistently. Writing this once in a 40-line hook beats copying it into 15 pages.
(Libraries such as TanStack Query do this and much more; ADR 0013 explains why we didn't use one.)

> **Primer — Custom hooks**
> A function whose name starts with `use` and which calls other hooks. It lets components
> share *stateful logic* (not UI). `useApi(loader, deps)` returns `{ data, error, loading,
> reload, setData }`, and `OrderPage` uses `setData` to show the updated order a payment returned.

### `utils/money.js`: exact paise from typed rupees

```js
export function rupeesToPaise(input) {
  const text = String(input ?? '')
    .replace(/[,\s₹]/g, '')
    .trim();
  const match = /^(\d+)(?:\.(\d{0,2}))?$/.exec(text);
```
> **Primer — Why `Number(x) * 100` is wrong for money**
> JavaScript numbers are binary floating point (IEEE 754), which can't represent most
> decimals exactly: `1.15 * 100` is `114.99999999999999`. Rounding hides most cases but not
> all. Python had the same trap (we used integer paise and `Decimal`). Here we never
> multiply a decimal at all: we split the **string** into rupees and paise digits and build
> the integer. A test asserts `1.15 * 100 !== 115` to keep the lesson visible.

`formatInr` uses `Intl.NumberFormat('en-IN', { currency: 'INR' })`, which knows Indian digit
grouping (₹12,34,567.89, lakh/crore), so no hand-written formatting is needed.

### `utils/dates.js`

Calendar dates such as `"2027-02-28"` are parsed as **noon UTC**. Midnight UTC would show as
27 February in time zones west of UTC, and noon is safe everywhere. `todayIst()` uses
`Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' })` because the `en-CA` locale formats
dates as `YYYY-MM-DD`. `ageOn()` mirrors order-service's `age_on`, so the age the UI warns
about is the age the server checks.

### `utils/validation.js`, `registration.js`, `pdf.js`, `catalogue.js`, `plannerProfile.js`

Client-side copies of server rules. **They exist for speed and kindness, never for security**:
the server re-checks everything, and anyone can send requests without our UI.
- `registration.js` has the same regexes as vehicle-status-service (a first version allowed
  1–4 trailing digits while the server requires 4; reading the backend fixed it).
- `pdf.js` checks the **magic bytes** (`%PDF`) like the analyzer does, using `FileReader`.
  The first version used `Blob.text()`, which doesn't exist in jsdom or older Safari, so the
  check silently fell through to "let the server decide". The failing test found it.
- `catalogue.js::quoteAgeFix` mirrors order-service's `AGE_MISMATCH` rules (term: quoted age =
  real age; health: eldest member ≥ policyholder) so checkout can offer a one-click re-price
  instead of a failed order.
- `plannerProfile.js` keeps what the person typed (text) and converts to the API's `ProfileIn`
  (integers, paise) only at the end. It never sends spouse income without a spouse, because the
  API rejects that combination (a cross-field rule from Chapter 05).

---

## Part F — Components and pages

### Styling: `styles/global.css` + CSS Modules

> **Primer — Design tokens and CSS custom properties**
> `--color-primary: #0f766e;` defines a variable, and `color: var(--color-primary)` uses it.
> All colours, spacing and radii are defined once in `:root`, and **dark mode** is one media
> query that redefines the tokens (`@media (prefers-color-scheme: dark)`). No component changes.

> **Primer — CSS Modules**
> `Button.module.css` is imported as an object: `styles.primary` becomes a unique class name
> such as `_primary_x1y2z`. Two components can both have a `.title` class without
> colliding. Global CSS is only for tokens and element defaults.

### Accessibility, built into the components

> **Primer — Accessibility (a11y) essentials**
> Screen readers announce the **role**, **name** and **state** of each element. Native
> elements provide them for free (`<button>`, `<a>`, `<label>`, `<table>`). **ARIA**
> attributes (`aria-describedby`, `aria-invalid`, `aria-expanded`, `aria-current`,
> `aria-live`) add them only where HTML has no element for the job. The first rule of ARIA
> is: if a native element exists, use it.

- `Field.jsx`: label `htmlFor` ↔ input `id` (from `useId()`, which gives a unique id per
  instance), plus `aria-describedby` pointing at the hint **and** the error, and
  `aria-invalid`. A screen reader user hears "Mobile number, invalid, 10 digits without +91.
  A 10-digit Indian mobile number…". The control is passed as a render function
  (`{(props) => <input {...props} />}`) so every kind of control gets the wiring.
- `Alert.jsx`: `role="alert"` (interrupts) for errors, `role="status"` (polite) otherwise,
  with a visually hidden "Error:" prefix because the icon is decorative.
- `Badge` + `utils/status.js`: colour comes from a tone, but the badge always shows the
  server's text label. "Colour is never the only signal" (CLAUDE.md §7). The compare table
  marks the best value with **★ and the words "Best:"**, not just a green background.
- `Layout.jsx`: a "Skip to main content" link (keyboard users skip the menu), and after every
  navigation focus moves to `<main>`. In an SPA nothing reloads, so without this a screen
  reader user would be left on the link they just activated, hearing nothing new.
- `PageHeader` sets one `<h1>` and the tab title (`useDocumentTitle`), which screen readers
  announce on navigation.
- `PlannerPage` moves focus to each step's heading when you click Next.
- `Header.jsx`: the mobile menu button reports `aria-expanded`. **A bug found in live
  testing:** below 400 px the word "Menu" was hidden with `display: none`, which also hides it
  from screen readers. With the icon `aria-hidden`, the button had **no name at all**. It is
  now hidden visually only (the `visually-hidden` technique).

### `ErrorBoundary.jsx`: the one class component

If any component throws while rendering, React 18 unmounts the **whole** tree, leaving a blank
white page. An error boundary catches the crash and shows a message instead; it needs
`getDerivedStateFromError`, which exists only for class components. `Layout` gives it
`key={pathname}`, so moving to another page creates a fresh boundary. We added it after the
browser console showed a hot-reload moment (an import not yet saved) blanking the catalogue.

### The feature pages (one paragraph each)

- **VehicleCheckPage**: normalises input (`mh-12 ab 1234` → `MH12AB1234`), catches impossible
  numbers locally, keeps the number in the URL (`?number=`) so results can be shared, and
  offers demo numbers as buttons. `VehicleResult` leads with the status in words.
- **PolicyDecoderPage**: a real `<input type="file">` inside a drag-and-drop zone (the input
  keeps keyboard and screen-reader access, while the zone adds drag-and-drop for mouse users).
  `AnalysisReport` shows severity counts, "read these first", filter buttons with
  `aria-pressed`, `FindingCard`s with collapsible evidence quotes, and what the document
  **doesn't** say.
- **PlannerPage**: a 4-step wizard with per-step validation and a progress list
  (`aria-current="step"`). `PlanResult` explains the plan, and when the catalogue is down it
  shows the advisor's note instead of products (graceful degradation from Chapter 05, now visible).
- **CataloguePage**: filters live in the **URL** (`useSearchParams`), so Back works and a
  filtered list can be bookmarked. Any filter change resets to page 1. Compare 2–4 products
  of one category, with a sticky compare bar.
- **ProductPage** + `QuoteForm`: the form is built from the product's `quote_hints` (entry
  ages, cover limits, add-ons), so it only offers values the server accepts. Cover amounts are
  whole lakhs between the limits. "Buy this policy" passes the quote **inputs** (never a price)
  to checkout in router state.
- **CheckoutPage**: re-prices on arrival (quotes expire), prefills from the profile, and
  shows nominee fields for life cover and a vehicle number for motor. The **age re-price
  prompt** blocks "Continue" until the price matches the date of birth.
- **OrderPage** + `PaymentPanel`: named test payment methods only (no card form, by design),
  then **polling** (below). Cancelling an issued policy needs a second, explicit confirmation
  that explains the pro-rata refund (`ConfirmButton`).
- **InboxPage**: shows `body_text` in a `<pre>`, never the HTML version through
  `dangerouslySetInnerHTML`. React escapes text, so even a hostile email can't run script in
  our page (XSS, Chapter 06).

### Idempotency from the browser (`CheckoutPage.jsx`)

```jsx
  const idempotencyKey = useRef(newIdempotencyKey('order'));
  ...
      const order = await createOrder(body, idempotencyKey.current);
      navigate(`/orders/${order.id}`, { replace: true });
    } catch (err) {
      if (!err.isAmbiguous) idempotencyKey.current = newIdempotencyKey('order');
```
- `useRef` holds a value across renders **without** causing re-renders, which is perfect for a key.
- **Keep the key** after an ambiguous failure (network drop, timeout, 5xx): the order may
  exist, and resending the same key returns it instead of creating a duplicate. The page says
  "It is safe to try again: you will not get a duplicate order."
- **Replace the key** after a definite 4xx: nothing was created, and the customer may now
  change the form. Reusing the old key with a different body would earn
  `IDEMPOTENCY_KEY_REUSED`.
- `crypto.randomUUID()` gives 122 random bits, so two customers will never collide.

### Polling an eventually consistent backend (`OrderPage.jsx`)

Paying returns as soon as payment-service records the money. The **order** changes a moment
later, when the signed webhook reaches order-service (Chapter 06's outbox). So the page polls
`GET /orders/{id}` once a second, up to 12 times, until the status leaves `pending_payment`.
If it is still pending after that, it says so calmly ("nothing is lost") with a "Check again"
button: the outbox will deliver, possibly after a retry. An `alive` ref stops the loop if
you leave the page. (A push channel such as WebSockets or Server-Sent Events would avoid
polling; for one short wait per purchase, polling is simpler and enough.)

---

## Part G — Testing the UI

> **Primer — React Testing Library and jsdom**
> Tests run in Node, where **jsdom** simulates a browser DOM. React Testing Library renders a
> component into it and gives you queries that mirror how people find things:
> `getByRole('button', { name: /pay/i })`, `getByLabelText('Email')`. Its philosophy: test
> what the user sees and does, not internal state. A bonus is that `getByLabelText` only works if the
> label is correctly associated, so **accessibility gets tested for free**. `user-event`
> simulates real typing and clicking (focus, keydown, input, keyup), not just one synthetic event.

- `src/test/render.jsx::renderPage` mounts a page inside a `MemoryRouter` and a **fake** auth
  context, and adds a `LocationProbe` so tests can assert where navigation went.
- `vi.mock('../api/orders.js', ...)` replaces a whole API module with mocks: page tests never
  touch the network (CLAUDE.md: tests must not need other services).
- `api/endpoints.test.js` is the counterweight: a **contract test** that checks every API
  function calls the exact gateway path and method. Without it, mocking the modules would
  hide a typo in a URL.
- `client.test.js` stubs `fetch` and covers JSON, 204, the error envelope, `Retry-After`,
  offline, timeout, proxy HTML pages, single-flight refresh, logout on rejected refresh, and
  staying logged in on a network blip.
- The headline behaviours each have a test: checkout reuses the Idempotency-Key after a
  network error and replaces it after a 422; paying waits for the webhook and then shows the
  policy number; registration shows "email taken" as the email field's description; the
  inbox shows `<b>` literally; a fifth product can't be added to the comparison.

**Results:** 22 test files, 114 tests. Coverage of the logic folders: `api/` 97%,
`context/` 94%, `hooks/` 95%, `utils/` 96%. Pages are at 73%: the untested ones are
simple lists (saved reports, saved plans, orders) and the home and account pages.

### Five things the tests and live checks caught

1. **Fixture drift.** The UI printed "₹11,180.00/year/year": the catalogue's display string
   already ends in "/year". The tests passed because the hand-written fixture said
   `"₹18,500"`. **A fixture must be copied from a real response**, or it tests an API that
   doesn't exist. The fixture now matches, the UI formats from the paise number, and a
   regression test checks for "/year/year".
2. **Implicit ARIA roles.** The test helper first used `<output>` to show the URL, and a test
   then found two elements with role "status". `<output>` has an *implicit* `role="status"`.
3. **`display: none` removes the accessible name** (the menu button, above).
4. **An absolutely positioned element escapes its scroll box.** At 360 px the compare page
   was 511 px wide. The table scrolled correctly inside its region, but the visually hidden
   `<caption>` (`position: absolute`) had no positioned ancestor, so its containing block was
   the whole page. One line, `position: relative` on the scroller, fixed it. It was found
   by **measuring** every page at 360 px (`scrollWidth`), not by looking at screenshots.
5. **PowerShell 5.1 encoding.** A quick `Get-Content … | Set-Content -Encoding utf8` edit of
   a test file read the BOM-less UTF-8 as ANSI, turned every `₹` into `â‚¹` and added a BOM.
   It's the same trap CLAUDE.md warns about for `.ps1` files. Use an editor (or the edit
   tool), or pass `-Encoding UTF8` to **both** commands.

### Live verification (all against the real services through the gateway)

Vehicle check (KA05MJ2024: "Expiring soon", 12 days) → login with the demo account → session
survived full page reloads → term life quote ₹16,770 with GST exempt → checkout with a date of
birth making the buyer 36 → re-price prompt → ₹25,881.17 → order ORD-2026-000110 → UPI test
payment → webhook → policy **IW/TRM/2026/000110** issued, free-look until 31 Dec 2026 →
policy email in the inbox → a real sample PDF decoded (12 findings) and saved → every page
loaded with zero console errors and measured exactly 360 px wide at phone size.

---

## Commands used in this phase

```powershell
cd frontend
npm install --no-fund --no-audit
npm install --save-dev --save-exact @vitest/coverage-v8@3.2.7
npx prettier --write .
npm run lint
npm run format:check
npx vitest run
npx vitest run --coverage
npx vite build
Copy-Item .env.example .env
cd ..
.\scripts\run-all.ps1          # now also starts the frontend on :5173
.\scripts\test-all.ps1         # now also runs eslint, prettier and vitest
.\scripts\stop-all.ps1
```

## Try it yourself

1. Run `.\scripts\run-all.ps1`, open <http://localhost:5173>, log in as the demo user and buy a
   bike policy. Then cancel it from the order page and read the refund email in the inbox.
2. Open DevTools → Application → Session storage. Find `insurewise.refresh_token`, reload,
   and watch it change (rotation). Close the tab and reopen the site: you're logged out.
3. DevTools → Network → set "Offline", then click "Continue to payment" at checkout. Read the
   message, go back online, and click again. One order, not two (check "My orders").
4. Press Tab on the home page. The first stop is "Skip to main content".
5. Shrink the window to 360 px wide and open the compare page. The table scrolls, the page does not.

## Check yourself

1. Why can't `VITE_API_BASE_URL` (or any `VITE_` variable) hold a secret?
2. What problem does single-flight token refresh solve, and why did StrictMode make it urgent?
3. Why is the access token kept only in memory, and what is the trade-off of `sessionStorage`
   for the refresh token?
4. Why does `AuthProvider` have a `loading` status?
5. When does the checkout keep its Idempotency-Key, and when does it make a new one? Why?
6. Why is `rupeesToPaise('1.15')` implemented with string handling?
7. Why does the order page poll after paying, and what does it do if the order is still pending?
8. Name three ways the UI makes sure colour is never the only signal.
9. Why must error boundaries be class components?
10. Why did the "/year/year" bug get past 112 passing tests?

<details><summary>Answers</summary>

1. They are baked into the JavaScript bundle at build time, and anyone can read the bundle.
2. Concurrent 401s would each refresh with the same rotating token, and the duplicates look
   like token theft, so the session would be revoked. StrictMode runs the session-resume
   effect twice in development, which would trigger exactly that on every reload.
3. Memory can't be read after the page closes, and is lost on reload. `sessionStorage`
   survives reloads but an XSS could read it, so the stronger option is an httpOnly cookie
   (needs gateway work).
4. While a saved session is being checked we don't know yet. Treating it as "guest" would
   flash a redirect to the login page.
5. It keeps the key after ambiguous failures (no response, timeout, 5xx), when the order may
   exist, and makes a new one after a definite 4xx (nothing created; the form may change).
6. Binary floating point can't represent 1.15 exactly (`1.15 * 100 = 114.999…`).
7. The order is updated asynchronously by a webhook. It polls once a second up to 12 times,
   then shows a calm "still confirming" message with a "Check again" button.
8. Badges always show text; the compare table marks "★ Best:"; the current nav item is bold
   and underlined; alerts have an icon plus a hidden "Error:" prefix; filter buttons use
   weight and `aria-pressed`.
9. React 18 provides `getDerivedStateFromError` / `componentDidCatch` only for classes.
10. The test fixture didn't match the real API response, so the tests checked a shape that
    didn't exist. Fixtures must be copied from real responses.
</details>

## Glossary additions
SPA · JSX · Component · Props · State · Hook · Effect (and cleanup) · StrictMode · Controlled
input · React Context · Client-side routing · Layout route · CSS Modules · Design token ·
HMR · Build-time environment variable · AbortController · Single-flight · sessionStorage ·
httpOnly cookie · ARIA · Accessible name · Focus management · Skip link · Error boundary ·
jsdom · React Testing Library · Contract test · Fixture drift · Polling · Containing block
