import type { BookingContextMeta } from '@/types/booking.types';

const STORAGE_PREFIX = 'reserva:booking-ctx:';

export function saveBookingContext(bookingId: string, meta: BookingContextMeta): void {
  if (typeof window === 'undefined' || !window.sessionStorage) return;
  try {
    window.sessionStorage.setItem(`${STORAGE_PREFIX}${bookingId}`, JSON.stringify(meta));
  } catch {
    // Ignore storage quota / privacy mode errors cleanly
  }
}

export function loadBookingContext(
  bookingId: string | undefined,
  locationState?: unknown
): BookingContextMeta | null {
  if (locationState && typeof locationState === 'object' && 'bookingContext' in locationState) {
    const candidate = (locationState as { bookingContext?: BookingContextMeta }).bookingContext;
    if (candidate && candidate.facilityId && candidate.facilityTimezone) {
      return candidate;
    }
  }

  if (!bookingId || typeof window === 'undefined' || !window.sessionStorage) {
    return null;
  }

  try {
    const raw = window.sessionStorage.getItem(`${STORAGE_PREFIX}${bookingId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as BookingContextMeta;
    if (parsed && parsed.facilityId && parsed.facilityTimezone) {
      return parsed;
    }
    return null;
  } catch {
    return null;
  }
}
