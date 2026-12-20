/**
 * App — React Router Configuration
 * ==================================
 * Public marketing routes, the existing valuation flow, compatibility health
 * dashboard, and a private founder workspace with explicit feature availability.
 */
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { useEffect } from 'react'
import { Toaster } from 'react-hot-toast'

import LandingPage   from '@/pages/LandingPage'
import ValuationPage from '@/pages/ValuationPage'
import ValuationLabPage from '@/pages/ValuationLabPage'
import NotFoundPage  from '@/pages/NotFoundPage'
import PublicLayout from '@/components/layout/PublicLayout'
import WorkspaceLayout from '@/components/layout/WorkspaceLayout'
import OverviewPage from '@/pages/OverviewPage'
import StartupsPage from '@/pages/StartupsPage'
import ContentPage from '@/pages/ContentPage'
import FinancialPlanner from '@/components/workspace/FinancialPlanner'
import RunwayCalculator from '@/components/workspace/RunwayCalculator'
import FundraisingCalculator from '@/components/workspace/FundraisingCalculator'
import CapTable from '@/components/workspace/CapTable'
import InvestorReadiness from '@/components/workspace/InvestorReadiness'
import Reports from '@/components/workspace/Reports'
import Settings from '@/components/workspace/Settings'
import PaymentCheckout from '@/components/workspace/PaymentCheckout'
import AdminPayments from '@/components/workspace/AdminPayments'
import RoadmapLandingPage from '@/pages/RoadmapLandingPage'
import RoadmapWizardPage from '@/pages/RoadmapWizardPage'
import RoadmapWorkspacePage from '@/pages/RoadmapWorkspacePage'
import ProgressPage from '@/pages/ProgressPage'
import AuthPage from '@/pages/AuthPage'
import { ForgotPasswordPage, ResetPasswordPage, VerifyEmailPage } from '@/pages/AccountRecoveryPages'
import RequireAuth from '@/components/auth/RequireAuth'
import { AuthProvider } from '@/contexts/AuthContext'
import { applyTheme } from '@/services/userSettings'
import ValueStrip from '@/components/landing/ValueStrip'
import '@/components/landing/landing.css'
import '@/components/layout/workspace.css'
import '@/components/roadmap/roadmap.css'
import '@/styles/theme.css'
import '@/styles/site.css'
import '@/styles/dashboard.css'

// Toast theme matching the dark brand palette
const TOAST_OPTIONS = {
  style: {
    background: '#1e2535',
    color: '#ffffff',
    border: '1px solid rgba(255,255,255,0.1)',
    borderRadius: '12px',
    fontSize: '14px',
    fontFamily: 'Inter, system-ui, sans-serif',
  },
  success: { iconTheme: { primary: '#34d399', secondary: '#1e2535' } },
  error:   { iconTheme: { primary: '#f87171', secondary: '#1e2535' } },
}

export default function App() {
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-color-scheme: dark)')
    const onChange = () => applyTheme()
    applyTheme()
    media?.addEventListener?.('change', onChange)
    return () => media?.removeEventListener?.('change', onChange)
  }, [])

  return (
    <BrowserRouter>
      <Toaster position="top-right" toastOptions={TOAST_OPTIONS} />
      <AuthProvider>
      <Routes>
        <Route path="/"          element={<LandingPage />}   />
        <Route path="/login" element={<AuthPage initialMode="login" />} />
        <Route path="/signup" element={<AuthPage initialMode="register" />} />
        <Route path="/register" element={<Navigate to="/signup" replace />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        <Route path="/valuation" element={<RequireAuth><ValuationPage /></RequireAuth>} />
        <Route path="/dashboard" element={<Navigate to="/app/overview" replace />} />
        <Route element={<PublicLayout />}>
          <Route path="/roadmap" element={<RoadmapLandingPage />} />
          <Route path="/roadmap/new" element={<RoadmapWizardPage />} />
          <Route path="/features" element={<Navigate to="/#features" replace />} />
          <Route path="/methodology" element={<Navigate to="/#methodology" replace />} />
          <Route path="/sample-report" element={<ValueStrip />} />
          <Route path="/pricing" element={<Navigate to="/#pricing" replace />} />
          <Route path="/about" element={<ContentPage page="about" />} />
          <Route path="/contact" element={<ContentPage page="contact" />} />
          <Route path="/privacy" element={<ContentPage page="privacy" />} />
          <Route path="/terms" element={<ContentPage page="terms" />} />
          <Route path="/faq" element={<Navigate to="/#faq" replace />} />
        </Route>
        <Route path="/app" element={<RequireAuth><WorkspaceLayout /></RequireAuth>}>
          <Route index element={<Navigate to="overview" replace />} />
          <Route path="overview" element={<OverviewPage />} />
          <Route path="startups" element={<StartupsPage />} />
          <Route path="valuation" element={<ValuationPage embedded />} />
          <Route path="valuation/lab" element={<ValuationLabPage />} />
          <Route path="financial-planner" element={<FinancialPlanner />} />
          <Route path="runway" element={<RunwayCalculator />} />
          <Route path="fundraising" element={<FundraisingCalculator />} />
          <Route path="cap-table" element={<CapTable />} />
          <Route path="readiness" element={<InvestorReadiness />} />
          <Route path="reports" element={<Reports />} />
          <Route path="roadmaps" element={<RoadmapWorkspacePage view="list" />} />
          <Route path="roadmaps/:roadmapId/progress" element={<RoadmapWorkspacePage view="progress" />} />
          <Route path="roadmaps/:roadmapId" element={<RoadmapWorkspacePage view="detail" />} />
          <Route path="progress" element={<ProgressPage />} />
          <Route path="progress/:projectId" element={<ProgressPage />} />
          <Route path="settings" element={<Settings />} />
          <Route path="checkout" element={<PaymentCheckout />} />
          <Route path="admin/payments" element={<AdminPayments />} />
        </Route>
        <Route path="/404"       element={<NotFoundPage />}  />
        <Route path="*"          element={<Navigate to="/404" replace />} />
      </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}
