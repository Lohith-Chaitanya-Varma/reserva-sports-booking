import React from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import { AdminLayout } from '@/components/layout/AdminLayout';
import { AppLayout } from '@/components/layout/AppLayout';
import { OwnerLayout } from '@/components/layout/OwnerLayout';
import { PageContainer } from '@/components/layout/PageContainer';
import { Card, CardContent } from '@/components/ui/Card';
import { AdminDashboardPage } from '@/pages/admin/AdminDashboardPage';
import { AdminFacilitiesPage } from '@/pages/admin/AdminFacilitiesPage';
import { AdminUsersPage } from '@/pages/admin/AdminUsersPage';
import { LoginPage } from '@/pages/auth/LoginPage';
import { RegisterPage } from '@/pages/auth/RegisterPage';
import { BookingHistoryPage } from '@/pages/customer/BookingHistoryPage';
import { CheckoutPage } from '@/pages/customer/CheckoutPage';
import { ConfirmationPage } from '@/pages/customer/ConfirmationPage';
import { BlackoutDatesPage } from '@/pages/owner/BlackoutDatesPage';
import { CreateFacilityPage } from '@/pages/owner/CreateFacilityPage';
import { FacilityDetailManagePage } from '@/pages/owner/FacilityDetailManagePage';
import { ManageFacilitiesPage } from '@/pages/owner/ManageFacilitiesPage';
import { ManageResourcesPage } from '@/pages/owner/ManageResourcesPage';
import { OperatingHoursPage } from '@/pages/owner/OperatingHoursPage';
import { OwnerAnalyticsPage } from '@/pages/owner/OwnerAnalyticsPage';
import { OwnerAnalyticsRedirectPage } from '@/pages/owner/OwnerAnalyticsRedirectPage';
import { OwnerDashboardPage } from '@/pages/owner/OwnerDashboardPage';
import { PricingRulesPage } from '@/pages/owner/PricingRulesPage';
import { FacilityDetailPage } from '@/pages/public/FacilityDetailPage';
import { FacilityDirectoryPage } from '@/pages/public/FacilityDirectoryPage';
import { HomePage } from '@/pages/public/HomePage';
import { ProtectedRoute } from './ProtectedRoute';
import { RoleRoute } from './RoleRoute';

const AdminNotFoundPage: React.FC = () => (
  <Card>
    <CardContent className="space-y-4 text-center">
      <h1 className="text-xl font-bold text-slate-900">Admin Page Not Found</h1>
      <p className="text-sm text-slate-600">
        The requested admin console section does not exist.
      </p>
      <Link
        to="/admin"
        className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
      >
        Back to Platform Overview
      </Link>
    </CardContent>
  </Card>
);

const OwnerNotFoundPage: React.FC = () => (
  <Card>
    <CardContent className="space-y-4 text-center">
      <h1 className="text-xl font-bold text-slate-900">Owner Page Not Found</h1>
      <p className="text-sm text-slate-600">
        The requested owner workspace section does not exist.
      </p>
      <Link
        to="/owner"
        className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
      >
        Back to Owner Portal
      </Link>
    </CardContent>
  </Card>
);

const NotFoundPage: React.FC = () => (
  <PageContainer narrow>
    <Card>
      <CardContent className="space-y-4 text-center">
        <h1 className="text-2xl font-bold text-slate-900">Page Not Found</h1>
        <p className="text-sm text-slate-600">
          The page you are looking for does not exist or has been moved.
        </p>
        <Link
          to="/"
          className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
        >
          Back to Home
        </Link>
      </CardContent>
    </Card>
  </PageContainer>
);

export const AppRoutes: React.FC = () => {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<HomePage />} />
        <Route path="/facilities" element={<FacilityDirectoryPage />} />
        <Route path="/facilities/:id" element={<FacilityDetailPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />

        <Route element={<ProtectedRoute />}>
          <Route element={<RoleRoute allowedRoles={['customer']} />}>
            <Route path="/bookings/:id/checkout" element={<CheckoutPage />} />
            <Route path="/bookings/:id/confirmation" element={<ConfirmationPage />} />
            <Route path="/my-bookings" element={<BookingHistoryPage />} />
          </Route>

          <Route element={<RoleRoute allowedRoles={['owner']} />}>
            <Route path="/owner" element={<OwnerLayout />}>
              <Route index element={<OwnerDashboardPage />} />
              <Route path="analytics" element={<OwnerAnalyticsRedirectPage />} />
              <Route path="facilities" element={<ManageFacilitiesPage />} />
              <Route path="facilities/new" element={<CreateFacilityPage />} />
              <Route path="facilities/:id" element={<FacilityDetailManagePage />} />
              <Route path="facilities/:id/analytics" element={<OwnerAnalyticsPage />} />
              <Route path="facilities/:id/resources" element={<ManageResourcesPage />} />
              <Route path="facilities/:id/hours" element={<OperatingHoursPage />} />
              <Route path="facilities/:id/blackouts" element={<BlackoutDatesPage />} />
              <Route path="facilities/:id/pricing" element={<PricingRulesPage />} />
              <Route path="*" element={<OwnerNotFoundPage />} />
            </Route>
          </Route>

          <Route element={<RoleRoute allowedRoles={['admin']} />}>
            <Route path="/admin" element={<AdminLayout />}>
              <Route index element={<AdminDashboardPage />} />
              <Route path="users" element={<AdminUsersPage />} />
              <Route path="facilities" element={<AdminFacilitiesPage />} />
              <Route path="*" element={<AdminNotFoundPage />} />
            </Route>
          </Route>
        </Route>

        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
};
