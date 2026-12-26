import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Building2, CheckCircle2, PauseCircle, Plus } from 'lucide-react';
import { FacilityStatusToggleModal } from '@/components/owner/FacilityStatusToggleModal';
import { OwnerFacilityCard } from '@/components/owner/OwnerFacilityCard';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { useOwnerFacilities } from '@/hooks/useOwnerFacilities';
import type { FacilityResponse } from '@/types/facility.types';
import { parseApiError } from '@/utils/errorUtils';

export const OwnerDashboardPage: React.FC = () => {
  const [toggleTarget, setToggleTarget] = useState<FacilityResponse | null>(null);

  const facilitiesQuery = useOwnerFacilities({ page: 1, limit: 100 });
  const totalFacilities = facilitiesQuery.data?.total ?? 0;
  const loadedFacilities = facilitiesQuery.data?.items ?? [];
  const needsExactCounts = totalFacilities > loadedFacilities.length;

  const activeCountQuery = useOwnerFacilities(
    {
      is_active: true,
      page: 1,
      limit: 1,
    },
    { enabled: needsExactCounts }
  );
  const inactiveCountQuery = useOwnerFacilities(
    {
      is_active: false,
      page: 1,
      limit: 1,
    },
    { enabled: needsExactCounts }
  );

  const counts = useMemo(() => {
    if (!facilitiesQuery.data) {
      return { total: 0, active: 0, inactive: 0 };
    }
    if (!needsExactCounts) {
      const active = loadedFacilities.filter((f) => f.is_active).length;
      const inactive = loadedFacilities.length - active;
      return { total: totalFacilities, active, inactive };
    }
    return {
      total: totalFacilities,
      active: activeCountQuery.data?.total ?? 0,
      inactive: inactiveCountQuery.data?.total ?? 0,
    };
  }, [
    facilitiesQuery.data,
    needsExactCounts,
    loadedFacilities,
    totalFacilities,
    activeCountQuery.data?.total,
    inactiveCountQuery.data?.total,
  ]);

  const recentFacilities = loadedFacilities.slice(0, 6);

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
            Owner Portal
          </h1>
          <p className="text-sm text-slate-600">
            Manage your sports facilities, monitor active status, and jump directly to court and schedule setup.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            to="/owner/facilities"
            className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            All Facilities
          </Link>
          <Link
            to="/owner/facilities/new"
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-reserva-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-reserva-700"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            New Facility
          </Link>
        </div>
      </div>

      {/* Facility Summary Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Card>
          <CardContent className="flex items-center justify-between p-5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Total Facilities
              </p>
              <p className="mt-2 text-3xl font-extrabold text-slate-900">
                {facilitiesQuery.isLoading ? '—' : counts.total}
              </p>
            </div>
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-slate-100 text-slate-700">
              <Building2 className="h-5 w-5" aria-hidden="true" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex items-center justify-between p-5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Active Facilities
              </p>
              <p className="mt-2 text-3xl font-extrabold text-reserva-700">
                {facilitiesQuery.isLoading ? '—' : counts.active}
              </p>
            </div>
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-reserva-100 text-reserva-700">
              <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex items-center justify-between p-5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Inactive Facilities
              </p>
              <p className="mt-2 text-3xl font-extrabold text-slate-700">
                {facilitiesQuery.isLoading ? '—' : counts.inactive}
              </p>
            </div>
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-amber-100 text-amber-700">
              <PauseCircle className="h-5 w-5" aria-hidden="true" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Facilities Section */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-bold text-slate-900">Your Facilities</h2>
            <p className="text-sm text-slate-600">
              Select a venue to edit details or configure resources, hours, blackouts, and pricing.
            </p>
          </div>
          {totalFacilities > recentFacilities.length && (
            <Link
              to="/owner/facilities"
              className="text-sm font-semibold text-reserva-700 hover:text-reserva-800"
            >
              View all {totalFacilities} facilities &rarr;
            </Link>
          )}
        </div>

        {facilitiesQuery.isLoading ? (
          <div
            aria-label="Loading owner facilities"
            className="grid grid-cols-1 gap-5 md:grid-cols-2"
          >
            {Array.from({ length: 2 }).map((_, idx) => (
              <Card key={idx} className="animate-pulse">
                <CardContent className="space-y-4">
                  <div className="h-6 w-2/3 rounded bg-slate-200" />
                  <div className="h-4 w-1/3 rounded bg-slate-100" />
                  <div className="h-12 w-full rounded bg-slate-100" />
                  <div className="flex justify-between pt-2">
                    <div className="h-8 w-24 rounded bg-slate-200" />
                    <div className="h-8 w-32 rounded bg-slate-200" />
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        ) : facilitiesQuery.error ? (
          <Alert variant="error" title="Could not load your facilities">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <span>{parseApiError(facilitiesQuery.error).message}</span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void facilitiesQuery.refetch()}
              >
                Try again
              </Button>
            </div>
          </Alert>
        ) : loadedFacilities.length === 0 ? (
          <Card>
            <CardContent className="flex flex-col items-center space-y-4 py-12 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-reserva-100 text-reserva-700">
                <Building2 className="h-6 w-6" aria-hidden="true" />
              </div>
              <div className="space-y-1">
                <h3 className="text-lg font-semibold text-slate-900">
                  No facilities registered yet
                </h3>
                <p className="max-w-md text-sm text-slate-600">
                  Create your first sports venue to start setting up courts, operating hours, blackout dates, and pricing rules.
                </p>
              </div>
              <Link
                to="/owner/facilities/new"
                className="inline-flex items-center gap-2 rounded-lg bg-reserva-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-reserva-700"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                Create First Facility
              </Link>
            </CardContent>
          </Card>
        ) : (
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            {recentFacilities.map((facility) => (
              <OwnerFacilityCard
                key={facility.id}
                facility={facility}
                onRequestToggleStatus={setToggleTarget}
              />
            ))}
          </div>
        )}
      </section>

      <FacilityStatusToggleModal
        facility={toggleTarget}
        onClose={() => setToggleTarget(null)}
      />
    </div>
  );
};
