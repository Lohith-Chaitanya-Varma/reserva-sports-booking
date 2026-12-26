import React from 'react';
import { SearchX } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import type { FacilityResponse } from '@/types/facility.types';
import { parseApiError } from '@/utils/errorUtils';
import { FacilityCard } from './FacilityCard';

export interface FacilityGridProps {
  facilities: FacilityResponse[];
  isLoading: boolean;
  error: unknown;
  onRetry: () => void;
  hasActiveFilters: boolean;
  onClearFilters: () => void;
}

export const FacilityGrid: React.FC<FacilityGridProps> = ({
  facilities,
  isLoading,
  error,
  onRetry,
  hasActiveFilters,
  onClearFilters,
}) => {
  if (isLoading && facilities.length === 0) {
    return (
      <div
        aria-label="Loading facilities"
        className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3"
      >
        {Array.from({ length: 6 }).map((_, idx) => (
          <Card key={idx} className="animate-pulse">
            <CardContent className="space-y-4">
              <div className="flex gap-2">
                <div className="h-5 w-16 rounded-full bg-slate-200" />
                <div className="h-5 w-14 rounded-full bg-slate-200" />
              </div>
              <div className="h-6 w-3/4 rounded bg-slate-200" />
              <div className="h-4 w-1/2 rounded bg-slate-200" />
              <div className="h-10 w-full rounded bg-slate-100" />
              <div className="h-9 w-full rounded-lg bg-slate-200" />
            </CardContent>
          </Card>
        ))}
      </div>
    );
  }

  if (error) {
    const parsed = parseApiError(error);
    return (
      <Alert variant="error" title="Could not load facilities">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <span>{parsed.message}</span>
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      </Alert>
    );
  }

  if (facilities.length === 0) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center space-y-3 py-12 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-500">
            <SearchX className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">No facilities found</h2>
          <p className="max-w-md text-sm text-slate-600">
            {hasActiveFilters
              ? 'No active sports venues matched your current city or sport filters.'
              : 'There are no active facilities listed right now. Please check back soon.'}
          </p>
          {hasActiveFilters && (
            <Button variant="outline" size="sm" onClick={onClearFilters}>
              Reset filters
            </Button>
          )}
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
      {facilities.map((facility) => (
        <FacilityCard key={facility.id} facility={facility} />
      ))}
    </div>
  );
};
