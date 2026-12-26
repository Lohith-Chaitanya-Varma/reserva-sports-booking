import type { OffsetPaginatedResponse } from './api.types';

export type BookingStatus =
  | 'pending_hold'
  | 'pending_payment'
  | 'confirmed'
  | 'expired'
  | 'payment_failed'
  | 'cancelled';

export interface BookingCreateRequest {
  resource_id: string;
  start_time: string;
  end_time: string;
  idempotency_key: string;
  notes?: string | null;
}

export interface BookingCancelRequest {
  cancellation_reason?: string | null;
}

export interface BookingResponse {
  id: string;
  customer_id: string;
  resource_id: string;
  start_time: string;
  end_time: string;
  status: BookingStatus;
  total_price: string | number;
  idempotency_key: string;
  notes: string | null;
  expires_at: string | null;
  created_at: string;
  confirmed_at: string | null;
  cancelled_at: string | null;
  cancellation_reason: string | null;
}

export type BookingListResponse = OffsetPaginatedResponse<BookingResponse>;

export interface BookingListParams {
  status?: BookingStatus;
  skip?: number;
  limit?: number;
}

/**
 * UI-only contextual metadata propagated via router state / sessionStorage
 * because BookingResponse returns flat resource_id without embedded facility details.
 */
export interface BookingContextMeta {
  facilityId: string;
  facilityName: string;
  facilityTimezone: string;
  resourceName: string;
  sportType?: string;
}
