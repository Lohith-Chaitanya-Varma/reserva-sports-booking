import React from 'react';
import { Link, Navigate } from 'react-router-dom';
import { BarChart3, Plus } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { useOwnerFacilities } from '@/hooks/useOwnerFacilities';
import { parseApiError } from '@/utils/errorUtils';

export const OwnerAnalyticsRedirectPage: React.FC = () => {
  const facilitiesQuery = useOwnerFacilities({ page: 1, limit: 100 });
  const facilities = facilitiesQuery.data?.items ?? [];

  if (facilitiesQuery.isLoading) {
    return (
      <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Loading facilities for analytics..." />
        <p className="text-sm text-slate-600">Loading your facilities...</p>
      </div>
    );
  }

  if (facilitiesQuery.error) {
    return (
      <Alert variant="error" title="Could not load facilities for analytics">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <span>{parseApiError(facilitiesQuery.error).message}</span>
          <Button variant="outline" size="sm" onClick={() => void facilitiesQuery.refetch()}>
            Try again
          </Button>
        </div>
      </Alert>
    );
  }

  if (facilities.length > 0) {
    return <Navigate to={`/owner/facilities/${facilities[0].id}/analytics`} replace />;
  }

  return (
    <Card>
      <CardContent className="flex flex-col items-center space-y-4 py-12 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-reserva-100 text-reserva-700">
          <BarChart3 className="h-6 w-6" aria-hidden="true" />
        </div>
        <div className="max-w-md space-y-1">
          <h1 className="text-lg font-bold text-slate-900">Create a facility to view analytics</h1>
          <p className="text-sm text-slate-600">
            Analytics track bookings, revenue, capacity utilisation, and peak booking hours per
            venue.
          </p>
        </div>
        <Link
          to="/owner/facilities/new"
          className="inline-flex items-center gap-2 rounded-lg bg-reserva-600 px-4 py-2 text-sm font-semibold text-white hover:bg-reserva-700"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          Create Facility
        </Link>
      </CardContent>
    </Card>
  );
};
