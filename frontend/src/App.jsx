import { Route, Routes } from 'react-router-dom';

import { Layout } from './components/Layout.jsx';
import { RequireAdmin } from './components/RequireAdmin.jsx';
import { RequireAuth } from './components/RequireAuth.jsx';
import { AccountPage } from './pages/AccountPage.jsx';
import { AdminAccessLogPage } from './pages/AdminAccessLogPage.jsx';
import { AdminClaimPage } from './pages/AdminClaimPage.jsx';
import { AdminClaimsPage } from './pages/AdminClaimsPage.jsx';
import { AdminKycListPage } from './pages/AdminKycListPage.jsx';
import { AdminKycPage } from './pages/AdminKycPage.jsx';
import { AdminDashboardPage } from './pages/AdminDashboardPage.jsx';
import { AdminOrderPage } from './pages/AdminOrderPage.jsx';
import { AdminOrdersPage } from './pages/AdminOrdersPage.jsx';
import { AdminPaymentsPage } from './pages/AdminPaymentsPage.jsx';
import { AnalysisHistoryPage } from './pages/AnalysisHistoryPage.jsx';
import { AnalysisPage } from './pages/AnalysisPage.jsx';
import { CataloguePage } from './pages/CataloguePage.jsx';
import { ClaimPage } from './pages/ClaimPage.jsx';
import { ClaimsPage } from './pages/ClaimsPage.jsx';
import { CheckoutPage } from './pages/CheckoutPage.jsx';
import { ComparePage } from './pages/ComparePage.jsx';
import { HomePage } from './pages/HomePage.jsx';
import { InboxPage } from './pages/InboxPage.jsx';
import { NewClaimPage } from './pages/NewClaimPage.jsx';
import { KycPage } from './pages/KycPage.jsx';
import { LoginPage } from './pages/LoginPage.jsx';
import { NotFoundPage } from './pages/NotFoundPage.jsx';
import { OrderPage } from './pages/OrderPage.jsx';
import { OrdersPage } from './pages/OrdersPage.jsx';
import { PlannerPage } from './pages/PlannerPage.jsx';
import { PolicyDecoderPage } from './pages/PolicyDecoderPage.jsx';
import { ProductPage } from './pages/ProductPage.jsx';
import { RegisterPage } from './pages/RegisterPage.jsx';
import { SavedPlanPage } from './pages/SavedPlanPage.jsx';
import { SavedPlansPage } from './pages/SavedPlansPage.jsx';
import { SmartSearchPage } from './pages/SmartSearchPage.jsx';
import { VehicleCheckPage } from './pages/VehicleCheckPage.jsx';

/** Every URL in the app. Pages that need a login are wrapped in <RequireAuth>. */
export function App() {
  const auth = (page) => <RequireAuth>{page}</RequireAuth>;
  const admin = (page) => <RequireAdmin>{page}</RequireAdmin>;

  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HomePage />} />

        {/* Features open to everyone */}
        <Route path="vehicle-check" element={<VehicleCheckPage />} />
        <Route path="policy-decoder" element={<PolicyDecoderPage />} />
        <Route path="planner" element={<PlannerPage />} />
        <Route path="policies" element={<CataloguePage />} />
        <Route path="smart-search" element={<SmartSearchPage />} />
        <Route path="policies/compare" element={<ComparePage />} />
        <Route path="policies/:slug" element={<ProductPage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="register" element={<RegisterPage />} />

        {/* Need a login */}
        <Route path="buy/:slug" element={auth(<CheckoutPage />)} />
        <Route path="orders" element={auth(<OrdersPage />)} />
        <Route path="orders/:orderId" element={auth(<OrderPage />)} />
        <Route path="inbox" element={auth(<InboxPage />)} />
        <Route path="kyc" element={auth(<KycPage />)} />
        <Route path="claims" element={auth(<ClaimsPage />)} />
        <Route path="claims/new" element={auth(<NewClaimPage />)} />
        <Route path="claims/:claimId" element={auth(<ClaimPage />)} />
        <Route path="account" element={auth(<AccountPage />)} />
        <Route path="policy-decoder/history" element={auth(<AnalysisHistoryPage />)} />
        <Route path="policy-decoder/reports/:id" element={auth(<AnalysisPage />)} />
        <Route path="planner/plans" element={auth(<SavedPlansPage />)} />
        <Route path="planner/plans/:id" element={auth(<SavedPlanPage />)} />

        <Route path="admin" element={admin(<AdminDashboardPage />)} />
        <Route path="admin/orders" element={admin(<AdminOrdersPage />)} />
        <Route path="admin/orders/:orderId" element={admin(<AdminOrderPage />)} />
        <Route path="admin/payments" element={admin(<AdminPaymentsPage />)} />
        <Route path="admin/claims" element={admin(<AdminClaimsPage />)} />
        <Route path="admin/kyc" element={admin(<AdminKycListPage />)} />
        <Route path="admin/access-log" element={admin(<AdminAccessLogPage />)} />
        <Route path="admin/kyc/:kycId" element={admin(<AdminKycPage />)} />
        <Route path="admin/claims/:claimId" element={admin(<AdminClaimPage />)} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
