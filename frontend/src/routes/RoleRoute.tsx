import React from 'react';
import { Link, Navigate, Outlet, useLocation } from 'react-router-dom';
import { ShieldAlert } from 'lucide-react';
import { PageContainer } from '@/components/layout/PageContainer';
import { Card, CardContent } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { getDefaultRouteForRole, useAuth } from '@/hooks/useAuth';
import type { UserRole } from '@/types/auth.types';

export interface RoleRouteProps {
  allowedRoles: UserRole[];
}

export const RoleRoute: React.FC<RoleRouteProps> = ({ allowedRoles }) => {
  const { user, isAuthenticated, isInitialized } = useAuth();
  const location = useLocation();

  if (!isInitialized) {
    return (
      <PageContainer className="flex min-h-[60vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Checking permissions..." />
        <p className="text-sm text-slate-600">Checking permissions...</p>
      </PageContainer>
    );
  }

  if (!isAuthenticated || !user) {
    const redirectTarget = `${location.pathname}${location.search}`;
    return (
      <Navigate
        to={`/login?redirect=${encodeURIComponent(redirectTarget)}`}
        replace
      />
    );
  }

  if (!allowedRoles.includes(user.role)) {
    const fallbackRoute = getDefaultRouteForRole(user.role);
    return (
      <PageContainer narrow>
        <Card>
          <CardContent className="space-y-4 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-amber-100 text-amber-700">
              <ShieldAlert className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h1 className="text-xl font-bold text-slate-900">Access Restricted</h1>
              <p className="text-sm text-slate-600">
                Your <span className="font-semibold capitalize">{user.role}</span> account does not
                have permission to view this page.
              </p>
            </div>
            <div>
              <Link
                to={fallbackRoute}
                className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
              >
                Go to your dashboard
              </Link>
            </div>
          </CardContent>
        </Card>
      </PageContainer>
    );
  }

  return <Outlet />;
};
