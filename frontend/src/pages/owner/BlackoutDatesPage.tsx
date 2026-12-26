import React, { useMemo, useRef, useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CalendarClock, CalendarOff, Plus, Trash2 } from 'lucide-react';
import { useForm } from 'react-hook-form';
import { ConfirmActionModal } from '@/components/owner/ConfirmActionModal';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import { Input } from '@/components/ui/Input';
import { Spinner } from '@/components/ui/Spinner';
import { useToast } from '@/components/ui/Toast';
import {
  useCreateBlackoutDate,
  useDeleteBlackoutDate,
  useOwnerFacility,
  useOwnerFacilityBlackouts,
} from '@/hooks/useOwnerFacilities';
import { blackoutDateFormSchema, type BlackoutDateFormValues } from '@/schemas/facility.schema';
import type { BlackoutDateResponse } from '@/types/facility.types';
import { getTodayInTimeZone } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

function formatBlackoutCalendarDate(ymd: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd);
  if (!match) return ymd;
  const dt = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  return new Intl.DateTimeFormat('en-US', {
    timeZone: 'UTC',
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  }).format(dt);
}

export const BlackoutDatesPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { showToast } = useToast();
  const [deleteTarget, setDeleteTarget] = useState<BlackoutDateResponse | null>(null);
  const createLockRef = useRef(false);
  const deleteLockRef = useRef(false);

  const facilityQuery = useOwnerFacility(id);
  const blackoutsQuery = useOwnerFacilityBlackouts(id);
  const createMutation = useCreateBlackoutDate();
  const deleteMutation = useDeleteBlackoutDate();

  const facility = facilityQuery.data;
  const blackouts = blackoutsQuery.data ?? [];

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<BlackoutDateFormValues>({
    resolver: zodResolver(blackoutDateFormSchema),
    defaultValues: {
      date: '',
      reason: '',
    },
  });

  const todayLocal = useMemo(
    () => (facility ? getTodayInTimeZone(facility.timezone) : ''),
    [facility]
  );

  const { upcoming, past } = useMemo(() => {
    const up: BlackoutDateResponse[] = [];
    const old: BlackoutDateResponse[] = [];
    for (const item of blackouts) {
      if (!todayLocal || item.date >= todayLocal) {
        up.push(item);
      } else {
        old.push(item);
      }
    }
    return { upcoming: up, past: old };
  }, [blackouts, todayLocal]);

  const parsedCreateError = createMutation.error ? parseApiError(createMutation.error) : null;
  const deleteErrorMessage = deleteMutation.error
    ? parseApiError(deleteMutation.error).message
    : null;

  const handleCreate = async (values: BlackoutDateFormValues) => {
    if (!id || createLockRef.current || createMutation.isPending) return;
    createLockRef.current = true;
    try {
      await createMutation.mutateAsync({
        facilityId: id,
        payload: values,
      });
      showToast(`Blackout date ${values.date} added.`, 'success');
      reset({ date: '', reason: '' });
    } catch {
      // Displayed via parsedCreateError
    } finally {
      createLockRef.current = false;
    }
  };

  const handleConfirmDelete = async () => {
    if (!id || !deleteTarget || deleteLockRef.current || deleteMutation.isPending) return;
    deleteLockRef.current = true;
    try {
      await deleteMutation.mutateAsync({
        facilityId: id,
        blackoutId: deleteTarget.id,
      });
      showToast(`Removed blackout date ${deleteTarget.date}.`, 'info');
      setDeleteTarget(null);
    } catch {
      // Displayed inside modal
    } finally {
      deleteLockRef.current = false;
    }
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

  const renderBlackoutRow = (item: BlackoutDateResponse, isPast: boolean) => {
    const isToday = !isPast && todayLocal === item.date;
    return (
      <li
        key={item.id}
        className="flex flex-col gap-3 px-6 py-4 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-bold text-slate-900">
              {formatBlackoutCalendarDate(item.date)}
            </span>
            <span className="font-mono text-xs text-slate-500">({item.date})</span>
            {isToday ? (
              <Badge variant="warning">Today</Badge>
            ) : isPast ? (
              <Badge variant="neutral">Past</Badge>
            ) : (
              <Badge variant="info">Upcoming</Badge>
            )}
          </div>
          <p className="text-sm text-slate-600">
            {item.reason || 'No closure reason provided.'}
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => {
            deleteMutation.reset();
            setDeleteTarget(item);
          }}
        >
          <Trash2 className="h-3.5 w-3.5 text-red-600" aria-hidden="true" />
          Delete
        </Button>
      </li>
    );
  };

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
                Blackout Dates
              </h1>
              <Badge variant={facility.is_active ? 'success' : 'neutral'}>
                {facility.is_active ? 'Facility Active' : 'Facility Inactive'}
              </Badge>
            </div>
            <p className="text-sm text-slate-600">
              Schedule full-day closures in <strong>{facility.timezone}</strong> for{' '}
              <span className="font-semibold text-slate-800">{facility.name}</span>.
            </p>
          </div>

          <Link
            to={`/owner/facilities/${facility.id}/hours`}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <CalendarClock className="h-4 w-4 text-slate-500" aria-hidden="true" />
            Weekly Operating Hours
          </Link>
        </div>
      </div>

      <Alert variant="info">
        Blackout dates block all bookable slots on the specified local calendar date in{' '}
        <strong>{facility.timezone}</strong>. To change an existing blackout date or its reason,
        delete the entry and create a new one.
      </Alert>

      {!facility.is_active && (
        <Alert variant="warning" title="Facility is currently inactive">
          You can prepare blackout dates now, though customers cannot book slots while{' '}
          <Link to={`/owner/facilities/${facility.id}`} className="font-semibold underline">
            {facility.name}
          </Link>{' '}
          is inactive.
        </Alert>
      )}

      {/* Add Blackout Form */}
      <Card>
        <CardHeader>
          <h2 className="text-base font-semibold text-slate-900">Add Blackout Date</h2>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(handleCreate)} className="space-y-4" noValidate>
            {parsedCreateError && (
              <Alert
                variant="error"
                title={
                  parsedCreateError.status === 409
                    ? 'Blackout date already exists'
                    : 'Could not add blackout date'
                }
              >
                {parsedCreateError.message}
              </Alert>
            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-12 sm:items-start">
              <div className="sm:col-span-4">
                <Input
                  label="Closure Date"
                  type="date"
                  required
                  disabled={createMutation.isPending}
                  helperText={`Local date in ${facility.timezone}`}
                  error={errors.date?.message}
                  {...register('date')}
                />
              </div>
              <div className="sm:col-span-6">
                <Input
                  label="Reason (optional)"
                  type="text"
                  placeholder="e.g. Public holiday, court resurfacing..."
                  disabled={createMutation.isPending}
                  helperText="Max 255 characters"
                  error={errors.reason?.message}
                  {...register('reason')}
                />
              </div>
              <div className="sm:col-span-2 sm:pt-7">
                <Button
                  type="submit"
                  className="w-full"
                  isLoading={createMutation.isPending}
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Add Date
                </Button>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Blackout Lists */}
      {blackoutsQuery.isLoading ? (
        <Card aria-label="Loading blackout dates" className="animate-pulse">
          <CardContent className="space-y-3">
            {Array.from({ length: 3 }).map((_, idx) => (
              <div key={idx} className="h-12 w-full rounded bg-slate-100" />
            ))}
          </CardContent>
        </Card>
      ) : blackoutsQuery.error ? (
        <Alert variant="error" title="Could not load blackout dates">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(blackoutsQuery.error).message}</span>
            <Button variant="outline" size="sm" onClick={() => void blackoutsQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      ) : blackouts.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center space-y-3 py-10 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-500">
              <CalendarOff className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h2 className="text-lg font-semibold text-slate-900">No blackout dates scheduled</h2>
              <p className="max-w-md text-sm text-slate-600">
                Add holidays or maintenance closures above to automatically suppress bookable slots
                for those dates.
              </p>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                Upcoming &amp; Today Closures
              </h2>
              <Badge variant="info">{upcoming.length}</Badge>
            </CardHeader>
            {upcoming.length === 0 ? (
              <CardContent className="text-sm text-slate-500">
                No upcoming blackout dates scheduled.
              </CardContent>
            ) : (
              <ul className="divide-y divide-slate-100">
                {upcoming.map((item) => renderBlackoutRow(item, false))}
              </ul>
            )}
          </Card>

          {past.length > 0 && (
            <Card>
              <CardHeader className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">Past Closures</h2>
                <Badge variant="neutral">{past.length}</Badge>
              </CardHeader>
              <ul className="divide-y divide-slate-100">
                {past.map((item) => renderBlackoutRow(item, true))}
              </ul>
            </Card>
          )}
        </div>
      )}

      <ConfirmActionModal
        isOpen={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleConfirmDelete}
        title="Delete Blackout Date"
        description={`Remove the blackout closure on ${deleteTarget?.date ?? ''}${
          deleteTarget?.reason ? ` (${deleteTarget.reason})` : ''
        }?`}
        warningText="Removing this blackout date restores normal operating-hours slot availability for that date."
        confirmLabel="Delete Blackout"
        confirmVariant="danger"
        isPending={deleteMutation.isPending}
        errorMessage={deleteErrorMessage}
      />
    </div>
  );
};
