import { useMemo } from 'react';
import { useQueries, useQuery } from '@tanstack/react-query';
import { facilitiesApi } from '@/api/facilities';
import { facilityKeys } from '@/hooks/useFacilities';
import type { BookingContextMeta, BookingResponse } from '@/types/booking.types';
import { loadBookingContext } from '@/utils/bookingContextStorage';

/**
 * Best-effort lookup resolving resourceId -> BookingContextMeta across active facilities
 * when sessionStorage context is unavailable (e.g. cold login / cleared storage).
 * Fails silently so missing/inactive facilities never break booking history rendering.
 */
export function useBookingContextLookup(bookings: BookingResponse[]): Map<string, BookingContextMeta> {
  const missingResourceIds = useMemo(() => {
    const needed = new Set<string>();
    for (const b of bookings) {
      if (!loadBookingContext(b.id)) {
        needed.add(b.resource_id);
      }
    }
    return Array.from(needed);
  }, [bookings]);

  const facilitiesQuery = useQuery({
    queryKey: facilityKeys.list({ page: 1, limit: 50 }),
    queryFn: () => facilitiesApi.listFacilities({ page: 1, limit: 50 }),
    enabled: missingResourceIds.length > 0,
    staleTime: 5 * 60_000,
    retry: false,
  });

  const facilities = facilitiesQuery.data?.items ?? [];

  const resourceQueries = useQueries({
    queries: facilities.map((fac) => ({
      queryKey: facilityKeys.resources(fac.id),
      queryFn: () => facilitiesApi.listFacilityResources(fac.id),
      enabled: missingResourceIds.length > 0 && facilities.length > 0,
      staleTime: 5 * 60_000,
      retry: false,
    })),
  });

  return useMemo(() => {
    const byBookingId = new Map<string, BookingContextMeta>();
    const byResourceId = new Map<string, BookingContextMeta>();

    facilities.forEach((fac, idx) => {
      const resources = resourceQueries[idx]?.data ?? [];
      for (const res of resources) {
        byResourceId.set(res.id, {
          facilityId: fac.id,
          facilityName: fac.name,
          facilityTimezone: fac.timezone,
          resourceName: res.name,
          sportType: res.sport_type,
        });
      }
    });

    for (const b of bookings) {
      const cached = loadBookingContext(b.id);
      if (cached) {
        byBookingId.set(b.id, cached);
      } else {
        const lookedUp = byResourceId.get(b.resource_id);
        if (lookedUp) {
          byBookingId.set(b.id, lookedUp);
        }
      }
    }

    return byBookingId;
  }, [bookings, facilities, resourceQueries]);
}
