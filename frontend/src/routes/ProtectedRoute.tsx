import React from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { PageContainer } from '@/components/layout/PageContainer';
import { Spinner } from '@/components/ui/Spinner';
import { useAuth } from '@/hooks/useAuth';

export const ProtectedRoute: React.FC = () => {
  const { isAuthenticated, isInitialized } = useAuth();
  const location = useLocation();

  if (!isInitialized) {
    return (
      <PageContainer className="flex min-h-[60vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Restoring session..." />
        <p className="text-sm text-slate-600">Restoring session...</p>
      </PageContainer>
    );
  }

  if (!isAuthenticated) {
    const redirectTarget = `${location.pathname}${location.search}`;
    return (
      <Navigate
        to={`/login?redirect=${encodeURIComponent(redirectTarget)}`}
        state={{ from: location }}
        replace
      />
    );
  }

  return <Outlet />;
};
