import React, { useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  CalendarOff,
  Clock,
  Globe,
  Mail,
  MapPin,
  Phone,
} from 'lucide-react';
import { AvailabilityGrid } from '@/components/facilities/AvailabilityGrid';
import { OperatingHoursList } from '@/components/facilities/OperatingHoursList';
import { ResourceCard } from '@/components/facilities/ResourceCard';
import { PageContainer } from '@/components/layout/PageContainer';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { useAuth } from '@/hooks/useAuth';
import { useResourceAvailability } from '@/hooks/useAvailability';
import { useCreateBookingHold } from '@/hooks/useBookings';
import {
  useFacility,
  useFacilityBlackouts,
  useFacilityHours,
  useFacilityResources,
} from '@/hooks/useFacilities';
import type { SlotResponse } from '@/types/availability.types';
import type { BookingContextMeta } from '@/types/booking.types';
import type { ResourceResponse } from '@/types/facility.types';
import { saveBookingContext } from '@/utils/bookingContextStorage';
import { getTodayInTimeZone, getWeekdayMondayIndex } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

const YMD_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export const FacilityDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { isAuthenticated, user } = useAuth();

  const [selectedSlot, setSelectedSlot] = useState<SlotResponse | null>(null);
  const [reserveError, setReserveError] = useState<unknown>(null);

  const attemptKeyRef = useRef<{ signature: string; key: string } | null>(null);
  const submitLockRef = useRef(false);

  const facilityQuery = useFacility(id);
  const resourcesQuery = useFacilityResources(id);
  const hoursQuery = useFacilityHours(id);
  const blackoutsQuery = useFacilityBlackouts(id);
  const createHoldMutation = useCreateBookingHold();

  const facility = facilityQuery.data;
  const resources = resourcesQuery.data ?? [];
  const hours = hoursQuery.data ?? [];
  const blackouts = blackoutsQuery.data ?? [];

  const paramResourceId = searchParams.get('resource');
  const paramDate = searchParams.get('date');

  const selectedResource: ResourceResponse | null = useMemo(() => {
    if (resources.length === 0) return null;
    if (paramResourceId) {
      const match = resources.find((r) => r.id === paramResourceId);
      if (match) return match;
    }
    return resources[0];
  }, [resources, paramResourceId]);

  const effectiveDate = useMemo(() => {
    if (!facility) return '';
    if (paramDate && YMD_PATTERN.test(paramDate)) {
      return paramDate;
    }
    return getTodayInTimeZone(facility.timezone);
  }, [facility, paramDate]);

  const availabilityQuery = useResourceAvailability(
    selectedResource?.id,
    effectiveDate || undefined
  );

  const handleSelectResource = (resource: ResourceResponse) => {
    setSelectedSlot(null);
    setReserveError(null);
    attemptKeyRef.current = null;
    const next = new URLSearchParams(searchParams);
    next.set('resource', resource.id);
    if (effectiveDate) next.set('date', effectiveDate);
    setSearchParams(next, { replace: true });
  };

  const handleDateChange = (nextDate: string) => {
    setSelectedSlot(null);
    setReserveError(null);
    attemptKeyRef.current = null;
    const next = new URLSearchParams(searchParams);
    if (selectedResource) next.set('resource', selectedResource.id);
    next.set('date', nextDate);
    setSearchParams(next, { replace: true });
  };

  const handleSelectSlot = (slot: SlotResponse) => {
    setSelectedSlot(slot);
    setReserveError(null);
  };

  const handleReserveSlot = async (notes?: string) => {
    if (!facility || !selectedResource || !selectedSlot) return;
    if (submitLockRef.current || createHoldMutation.isPending) return;

    const cleanNotes = notes?.trim() || undefined;
    const signature = `${selectedResource.id}:${selectedSlot.start}:${selectedSlot.end}:${cleanNotes ?? ''}`;
    if (!attemptKeyRef.current || attemptKeyRef.current.signature !== signature) {
      attemptKeyRef.current = {
        signature,
        key: generateIdempotencyKey(),
      };
    }

    submitLockRef.current = true;
    setReserveError(null);

    try {
      const booking = await createHoldMutation.mutateAsync({
        resource_id: selectedResource.id,
        start_time: selectedSlot.start,
        end_time: selectedSlot.end,
        idempotency_key: attemptKeyRef.current.key,
        notes: cleanNotes,
      });

      const bookingContext: BookingContextMeta = {
        facilityId: facility.id,
        facilityName: facility.name,
        facilityTimezone: facility.timezone,
        resourceName: selectedResource.name,
        sportType: selectedResource.sport_type,
      };
      saveBookingContext(booking.id, bookingContext);
      attemptKeyRef.current = null;

      navigate(`/bookings/${booking.id}/checkout`, {
        state: { bookingContext },
      });
    } catch (err) {
      const parsed = parseApiError(err);
      setReserveError(parsed);

      if (parsed.status === 409) {
        // Slot was claimed concurrently: clear stale selection and force fresh availability fetch
        setSelectedSlot(null);
        attemptKeyRef.current = null;
        void availabilityQuery.refetch();
      } else if (parsed.status === 422) {
        // Clear attempt key if validation / idempotency mismatch occurred
        attemptKeyRef.current = null;
      }
    } finally {
      submitLockRef.current = false;
    }
  };

  if (facilityQuery.isLoading) {
    return (
      <PageContainer className="flex min-h-[55vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Loading facility details..." />
        <p className="text-sm text-slate-600">Loading venue details...</p>
      </PageContainer>
    );
  }

  if (facilityQuery.error || !facility) {
    const parsed = facilityQuery.error ? parseApiError(facilityQuery.error) : null;

    return (
      <PageContainer className="space-y-4">
        <Link
          to="/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to facilities
        </Link>
        <Alert variant="error" title="Unable to load facility">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parsed?.message || 'The requested facility could not be found.'}</span>
            {parsed?.status !== 404 && (
              <Button variant="outline" size="sm" onClick={() => void facilityQuery.refetch()}>
                Retry
              </Button>
            )}
          </div>
        </Alert>
      </PageContainer>
    );
  }

  const addressSummary = [facility.address_line, facility.city, facility.country]
    .filter(Boolean)
    .join(', ');
  const highlightedDay = effectiveDate ? getWeekdayMondayIndex(effectiveDate) : undefined;
  const upcomingBlackouts = blackouts.filter(
    (b) => b.date >= getTodayInTimeZone(facility.timezone)
  );
  const loginRedirectUrl = `/login?redirect=${encodeURIComponent(
    `${location.pathname}${location.search}`
  )}`;

  return (
    <PageContainer className="space-y-8">
      <div>
        <Link
          to="/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to facilities
        </Link>
      </div>

      {/* Facility Overview Header */}
      <Card>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {facility.sport_categories.map((sport) => (
              <Badge key={sport} variant="success" className="capitalize">
                {sport}
              </Badge>
            ))}
          </div>

          <div className="space-y-2">
            <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
              {facility.name}
            </h1>
            {facility.description && (
              <p className="max-w-3xl text-sm text-slate-600 sm:text-base">
                {facility.description}
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3 border-t border-slate-100 pt-4 text-sm text-slate-600 sm:grid-cols-2 lg:grid-cols-4">
            {addressSummary && (
              <div className="flex items-start gap-2">
                <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                <span>{addressSummary}</span>
              </div>
            )}
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
              <span>Timezone: {facility.timezone}</span>
            </div>
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
              <span>Hold window: {facility.hold_duration_minutes} minutes</span>
            </div>
            {facility.phone && (
              <div className="flex items-center gap-2">
                <Phone className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                <span>{facility.phone}</span>
              </div>
            )}
            {facility.email && (
              <div className="flex items-center gap-2">
                <Mail className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                <span className="truncate">{facility.email}</span>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Main Content + Schedule Sidebar */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-bold text-slate-900">Select a Court / Resource</h2>
              <p className="text-sm text-slate-600">
                Choose a bookable surface to view open slots and pricing.
              </p>
            </CardHeader>
            <CardContent>
              {resourcesQuery.isLoading ? (
                <div className="flex items-center gap-2 py-6 text-sm text-slate-500">
                  <Spinner size="sm" label="Loading resources..." />
                  <span>Loading courts...</span>
                </div>
              ) : resourcesQuery.error ? (
                <Alert variant="error" title="Could not load resources">
                  {parseApiError(resourcesQuery.error).message}
                </Alert>
              ) : resources.length === 0 ? (
                <p className="py-4 text-sm text-slate-500">
                  No active courts or resources are currently configured at this venue.
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {resources.map((resource) => (
                    <ResourceCard
                      key={resource.id}
                      resource={resource}
                      isSelected={selectedResource?.id === resource.id}
                      onSelect={handleSelectResource}
                    />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {effectiveDate && (
            <AvailabilityGrid
              facilityTimezone={facility.timezone}
              holdDurationMinutes={facility.hold_duration_minutes}
              selectedResource={selectedResource}
              selectedDate={effectiveDate}
              onDateChange={handleDateChange}
              availability={availabilityQuery.data}
              isLoading={availabilityQuery.isLoading}
              error={availabilityQuery.error}
              onRetry={() => void availabilityQuery.refetch()}
              selectedSlot={selectedSlot}
              onSelectSlot={handleSelectSlot}
              blackouts={blackouts}
              hours={hours}
              isAuthenticated={isAuthenticated}
              userRole={user?.role}
              loginRedirectUrl={loginRedirectUrl}
              onReserveSlot={handleReserveSlot}
              isReserving={createHoldMutation.isPending}
              reserveError={reserveError}
              onDismissReserveError={() => setReserveError(null)}
            />
          )}
        </div>

        <aside className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-base font-bold text-slate-900">Operating Hours</h2>
              <p className="text-xs text-slate-500">All times shown in {facility.timezone}</p>
            </CardHeader>
            <CardContent>
              {hoursQuery.isLoading ? (
                <Spinner size="sm" label="Loading operating hours..." />
              ) : hoursQuery.error ? (
                <Alert variant="error">{parseApiError(hoursQuery.error).message}</Alert>
              ) : (
                <OperatingHoursList hours={hours} highlightedDay={highlightedDay} />
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-base font-bold text-slate-900">Upcoming Blackout Dates</h2>
            </CardHeader>
            <CardContent>
              {blackoutsQuery.isLoading ? (
                <Spinner size="sm" label="Loading blackout dates..." />
              ) : blackoutsQuery.error ? (
                <Alert variant="error">{parseApiError(blackoutsQuery.error).message}</Alert>
              ) : upcomingBlackouts.length === 0 ? (
                <p className="text-sm text-slate-500">No upcoming scheduled closures.</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {upcomingBlackouts.map((item) => (
                    <li
                      key={item.id}
                      className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-amber-900"
                    >
                      <CalendarOff className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
                      <div>
                        <p className="font-semibold">{item.date}</p>
                        {item.reason && <p className="text-xs text-amber-800">{item.reason}</p>}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </aside>
      </div>
    </PageContainer>
  );
};
