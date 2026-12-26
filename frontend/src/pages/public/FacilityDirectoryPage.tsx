import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { FacilityFilters } from '@/components/facilities/FacilityFilters';
import { FacilityGrid } from '@/components/facilities/FacilityGrid';
import { PageContainer } from '@/components/layout/PageContainer';
import { Button } from '@/components/ui/Button';
import { useFacilities } from '@/hooks/useFacilities';

const PAGE_LIMIT = 9;

export const FacilityDirectoryPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();

  const sport = searchParams.get('sport') ?? '';
  const city = searchParams.get('city') ?? '';
  const rawPage = Number(searchParams.get('page') ?? '1');
  const page = Number.isInteger(rawPage) && rawPage >= 1 ? rawPage : 1;

  const facilitiesQuery = useFacilities({
    sport: sport || undefined,
    city: city || undefined,
    page,
    limit: PAGE_LIMIT,
  });

  const data = facilitiesQuery.data;
  const facilities = data?.items ?? [];
  const total = data?.total ?? 0;
  const totalPages = data?.pages ?? 1;

  const updateParams = (next: { sport?: string; city?: string; page?: number }) => {
    const params = new URLSearchParams();
    if (next.sport) params.set('sport', next.sport);
    if (next.city) params.set('city', next.city);
    if (next.page && next.page > 1) params.set('page', String(next.page));
    setSearchParams(params);
  };

  const handleApplyFilters = (next: { sport: string; city: string }) => {
    updateParams({ sport: next.sport, city: next.city, page: 1 });
  };

  const handleClearFilters = () => {
    setSearchParams(new URLSearchParams());
  };

  const handlePageChange = (nextPage: number) => {
    updateParams({ sport, city, page: nextPage });
  };

  const rangeStart = total === 0 ? 0 : (page - 1) * PAGE_LIMIT + 1;
  const rangeEnd = Math.min(total, page * PAGE_LIMIT);

  return (
    <PageContainer className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
          Sports Facilities Directory
        </h1>
        <p className="text-sm text-slate-600">
          Filter active venues by city and sport category, then select a court to inspect real-time slots.
        </p>
      </div>

      <FacilityFilters
        sport={sport}
        city={city}
        onApply={handleApplyFilters}
        onClear={handleClearFilters}
      />

      {!facilitiesQuery.isLoading && !facilitiesQuery.error && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-600">
          <p>
            {total === 0
              ? '0 facilities matched'
              : `Showing ${rangeStart}–${rangeEnd} of ${total} ${total === 1 ? 'facility' : 'facilities'}`}
          </p>
          {facilitiesQuery.isFetching && (
            <span className="text-xs text-slate-500">Updating results...</span>
          )}
        </div>
      )}

      <FacilityGrid
        facilities={facilities}
        isLoading={facilitiesQuery.isLoading}
        error={facilitiesQuery.error}
        onRetry={() => void facilitiesQuery.refetch()}
        hasActiveFilters={Boolean(sport || city)}
        onClearFilters={handleClearFilters}
      />

      {totalPages > 1 && (
        <nav
          aria-label="Facility directory pagination"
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
              onClick={() => handlePageChange(page - 1)}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => handlePageChange(page + 1)}
            >
              Next
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </nav>
      )}
    </PageContainer>
  );
};
