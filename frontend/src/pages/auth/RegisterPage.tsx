import React from 'react';
import { Navigate, useSearchParams } from 'react-router-dom';
import { RegisterForm } from '@/components/auth/RegisterForm';
import { PageContainer } from '@/components/layout/PageContainer';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { getDefaultRouteForRole, sanitizeRedirectPath, useAuth } from '@/hooks/useAuth';

export const RegisterPage: React.FC = () => {
  const { user, isAuthenticated, isInitialized } = useAuth();
  const [searchParams] = useSearchParams();
  const safeRedirect = sanitizeRedirectPath(searchParams.get('redirect'));

  if (!isInitialized) {
    return (
      <PageContainer narrow className="flex min-h-[60vh] items-center justify-center">
        <Spinner size="lg" label="Checking authentication status..." />
      </PageContainer>
    );
  }

  if (isAuthenticated && user) {
    return <Navigate to={safeRedirect ?? getDefaultRouteForRole(user.role)} replace />;
  }

  return (
    <PageContainer narrow>
      <Card>
        <CardHeader>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Create your RESERVA account
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Book sports courts in seconds or manage your venue schedule.
          </p>
        </CardHeader>
        <CardContent>
          <RegisterForm />
        </CardContent>
      </Card>
    </PageContainer>
  );
};
