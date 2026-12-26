import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Building2, ChevronLeft, ChevronRight, Plus } from 'lucide-react';
import { FacilityStatusToggleModal } from '@/components/owner/FacilityStatusToggleModal';
import { OwnerFacilityCard } from '@/components/owner/OwnerFacilityCard';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { useOwnerFacilities } from '@/hooks/useOwnerFacilities';
import type { FacilityResponse } from '@/types/facility.types';
import { cn } from '@/utils/cn';
import { parseApiError } from '@/utils/errorUtils';

const PAGE_LIMIT = 8;

type StatusFilter = 'all' | 'active' | 'inactive';

const FILTER_OPTIONS: Array<{ id: StatusFilter; label: string; isActive?: boolean }> = [
  { id: 'all', label: 'All Facilities' },
  { id: 'active', label: 'Active', isActive: true },
  { id: 'inactive', label: 'Inactive', isActive: false },
];

function isValidStatusFilter(raw: string | null): raw is StatusFilter {
  return raw === 'all' || raw === 'active' || raw === 'inactive';
}

export const ManageFacilitiesPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [toggleTarget, setToggleTarget] = useState<FacilityResponse | null>(null);

  const rawStatus = searchParams.get('status');
  const statusFilter: StatusFilter = isValidStatusFilter(rawStatus) ? rawStatus : 'all';
  const rawPage = Number(searchParams.get('page') ?? '1');
  const page = Number.isInteger(rawPage) && rawPage >= 1 ? rawPage : 1;

  const selectedOption = FILTER_OPTIONS.find((opt) => opt.id === statusFilter)!;

  const facilitiesQuery = useOwnerFacilities({
    is_active: selectedOption.isActive,
    page,
    limit: PAGE_LIMIT,
  });

  const facilities = facilitiesQuery.data?.items ?? [];
  const total = facilitiesQuery.data?.total ?? 0;
  const totalPages = facilitiesQuery.data?.pages ?? 1;

  const setFilterAndPage = (nextStatus: StatusFilter, nextPage: number) => {
    const params = new URLSearchParams();
    if (nextStatus !== 'all') params.set('status', nextStatus);
    if (nextPage > 1) params.set('page', String(nextPage));
    setSearchParams(params);
  };

  const rangeStart = total === 0 ? 0 : (page - 1) * PAGE_LIMIT + 1;
  const rangeEnd = Math.min(total, (page - 1) * PAGE_LIMIT + facilities.length);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
            My Facilities
          </h1>
          <p className="text-sm text-slate-600">
            Browse, filter, activate, or deactivate all sports venues in your portfolio.
          </p>
        </div>

        <Link
          to="/owner/facilities/new"
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-reserva-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-reserva-700"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          New Facility
        </Link>
      </div>

      {/* Status Filter Tabs */}
      <div
        role="tablist"
        aria-label="Filter facilities by status"
        className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3"
      >
        <div className="flex flex-wrap gap-2">
          {FILTER_OPTIONS.map((opt) => {
            const isSelected = statusFilter === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                onClick={() => setFilterAndPage(opt.id, 1)}
                className={cn(
                  'rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-reserva-500',
                  isSelected
                    ? 'bg-reserva-600 text-white shadow-sm'
                    : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                )}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        {!facilitiesQuery.isLoading && !facilitiesQuery.error && (
          <p className="text-xs text-slate-600">
            {total === 0
              ? '0 facilities'
              : `Showing ${rangeStart}–${rangeEnd} of ${total} ${total === 1 ? 'facility' : 'facilities'}`}
          </p>
        )}
      </div>

      {/* Content */}
      {facilitiesQuery.isLoading ? (
        <div
          aria-label="Loading facilities"
          className="grid grid-cols-1 gap-5 md:grid-cols-2"
        >
          {Array.from({ length: 4 }).map((_, idx) => (
            <Card key={idx} className="animate-pulse">
              <CardContent className="space-y-4">
                <div className="h-6 w-2/3 rounded bg-slate-200" />
                <div className="h-4 w-1/3 rounded bg-slate-100" />
                <div className="h-12 w-full rounded bg-slate-100" />
              </CardContent>
            </Card>
          ))}
        </div>
      ) : facilitiesQuery.error ? (
        <Alert variant="error" title="Could not load facilities">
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
      ) : facilities.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center space-y-4 py-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-500">
              <Building2 className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h2 className="text-lg font-semibold text-slate-900">
                {statusFilter === 'all'
                  ? 'No facilities created yet'
                  : `No ${statusFilter} facilities`}
              </h2>
              <p className="max-w-md text-sm text-slate-600">
                {statusFilter === 'all'
                  ? 'Add your first sports venue to start managing courts, operating hours, and pricing.'
                  : 'Switch status filters or create a new facility.'}
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-3">
              {statusFilter !== 'all' && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setFilterAndPage('all', 1)}
                >
                  Show All Facilities
                </Button>
              )}
              <Link
                to="/owner/facilities/new"
                className="inline-flex items-center gap-2 rounded-lg bg-reserva-600 px-4 py-2 text-sm font-semibold text-white hover:bg-reserva-700"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                New Facility
              </Link>
            </div>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            {facilities.map((facility) => (
              <OwnerFacilityCard
                key={facility.id}
                facility={facility}
                onRequestToggleStatus={setToggleTarget}
              />
            ))}
          </div>

          {totalPages > 1 && (
            <nav
              aria-label="Owner facilities pagination"
              className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 pt-4"
            >
              <p className="text-sm text-slate-600">
                Page <span className="font-semibold text-slate-900">{page}</span> of{' '}
                <span className="font-semibold text-slate-900">{totalPages}</span>
              </p>

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setFilterAndPage(statusFilter, page - 1)}
                >
                  <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                  Previous
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => setFilterAndPage(statusFilter, page + 1)}
                >
                  Next
                  <ChevronRight className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            </nav>
          )}
        </>
      )}

      <FacilityStatusToggleModal
        facility={toggleTarget}
        onClose={() => setToggleTarget(null)}
      />
    </div>
  );
};
