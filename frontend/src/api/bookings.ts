import { apiClient } from './client';
import type {
  BookingCancelRequest,
  BookingCreateRequest,
  BookingListParams,
  BookingListResponse,
  BookingResponse,
} from '@/types/booking.types';

export const bookingsApi = {
  async createBookingHold(payload: BookingCreateRequest): Promise<BookingResponse> {
    const response = await apiClient.post<BookingResponse>('/bookings', payload);
    return response.data;
  },

  async listCustomerBookings(params: BookingListParams = {}): Promise<BookingListResponse> {
    const cleanParams: Record<string, string | number> = {};
    if (params.status) cleanParams.status = params.status;
    if (params.skip !== undefined) cleanParams.skip = params.skip;
    if (params.limit !== undefined) cleanParams.limit = params.limit;

    const response = await apiClient.get<BookingListResponse>('/bookings', {
      params: cleanParams,
    });
    return response.data;
  },

  async getBookingById(bookingId: string): Promise<BookingResponse> {
    const response = await apiClient.get<BookingResponse>(`/bookings/${bookingId}`);
    return response.data;
  },

  async cancelBooking(
    bookingId: string,
    payload?: BookingCancelRequest
  ): Promise<BookingResponse> {
    const response = await apiClient.post<BookingResponse>(
      `/bookings/${bookingId}/cancel`,
      payload ?? {}
    );
    return response.data;
  },
};
