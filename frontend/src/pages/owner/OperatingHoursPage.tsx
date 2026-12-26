import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CalendarOff, Globe } from 'lucide-react';
import { OperatingHoursEditor } from '@/components/owner/OperatingHoursEditor';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { useToast } from '@/components/ui/Toast';
import {
  useOwnerFacility,
  useOwnerFacilityHours,
  useSetFacilityHours,
} from '@/hooks/useOwnerFacilities';
import type { OperatingHoursEntry } from '@/types/facility.types';
import { parseApiError } from '@/utils/errorUtils';

export const OperatingHoursPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { showToast } = useToast();

  const facilityQuery = useOwnerFacility(id);
  const hoursQuery = useOwnerFacilityHours(id);
  const saveHoursMutation = useSetFacilityHours();

  const facility = facilityQuery.data;

  const handleSaveHours = async (hours: OperatingHoursEntry[]) => {
    if (!id) return;
    await saveHoursMutation.mutateAsync({
      facilityId: id,
      payload: { hours },
    });
    showToast('Weekly operating hours saved.', 'success');
  };

  if (facilityQuery.isLoading) {
    return (
      <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Loading facility..." />
        <p className="text-sm text-slate-600">Loading facility details...</p>
      </div>
    );
  }

  if (facilityQuery.error || !facility) {
    const parsed = facilityQuery.error ? parseApiError(facilityQuery.error) : null;
    return (
      <div className="space-y-4">
        <Link
          to="/owner/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to My Facilities
        </Link>
        <Alert variant="error" title="Could not load facility">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parsed?.message ?? 'Facility not found.'}</span>
            <Button variant="outline" size="sm" onClick={() => void facilityQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="space-y-3">
        <Link
          to={`/owner/facilities/${facility.id}`}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to {facility.name}
        </Link>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
                Operating Hours
              </h1>
              <Badge variant={facility.is_active ? 'success' : 'neutral'}>
                {facility.is_active ? 'Facility Active' : 'Facility Inactive'}
              </Badge>
            </div>
            <p className="text-sm text-slate-600">
              Configure the 7-day booking schedule for{' '}
              <span className="font-semibold text-slate-800">{facility.name}</span>.
            </p>
          </div>

          <Link
            to={`/owner/facilities/${facility.id}/blackouts`}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <CalendarOff className="h-4 w-4 text-slate-500" aria-hidden="true" />
            Manage Blackout Dates
          </Link>
        </div>
      </div>

      {/* Timezone Explanation */}
      <Alert variant="info" title={`Facility Timezone: ${facility.timezone}`}>
        <div className="flex items-start gap-2">
          <Globe className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" aria-hidden="true" />
          <span>
            Operating hours are evaluated in <strong>{facility.timezone}</strong>. Choose{' '}
            <strong>Custom hours</strong> with a closing time earlier than opening time (e.g.{' '}
            <code>18:00</code> to <code>02:00</code>) for overnight schedules closing on the next
            local calendar day, or select <strong>Open 24 Hours</strong> for continuous operation.
          </span>
        </div>
      </Alert>

      {!facility.is_active && (
        <Alert variant="warning" title="Facility is currently inactive">
          Schedule updates are saved safely, though customers cannot book slots until{' '}
          <Link to={`/owner/facilities/${facility.id}`} className="font-semibold underline">
            {facility.name}
          </Link>{' '}
          is reactivated.
        </Alert>
      )}

      {/* Hours Content */}
      {hoursQuery.isLoading ? (
        <Card aria-label="Loading operating hours" className="animate-pulse">
          <CardContent className="space-y-4">
            {Array.from({ length: 7 }).map((_, idx) => (
              <div key={idx} className="h-10 w-full rounded bg-slate-100" />
            ))}
          </CardContent>
        </Card>
      ) : hoursQuery.error ? (
        <Alert variant="error" title="Could not load operating hours">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(hoursQuery.error).message}</span>
            <Button variant="outline" size="sm" onClick={() => void hoursQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      ) : (
        <OperatingHoursEditor
          facilityTimezone={facility.timezone}
          serverHours={hoursQuery.data ?? []}
          onSave={handleSaveHours}
          isSaving={saveHoursMutation.isPending}
          saveError={saveHoursMutation.error}
        />
      )}
    </div>
  );
};
