import { apiClient } from './client';
import type {
  PaymentInitiateRequest,
  PaymentInitiateResponse,
  PaymentResponse,
  PaymentSimulateRequest,
  PaymentSimulateResponse,
} from '@/types/payment.types';

export const paymentsApi = {
  async initiatePayment(payload: PaymentInitiateRequest): Promise<PaymentInitiateResponse> {
    const response = await apiClient.post<PaymentInitiateResponse>('/payments/initiate', payload);
    return response.data;
  },

  async simulatePayment(payload: PaymentSimulateRequest): Promise<PaymentSimulateResponse> {
    const response = await apiClient.post<PaymentSimulateResponse>('/payments/simulate', payload);
    return response.data;
  },

  /**
   * Payment inquiry keyed strictly by booking_id per GET /api/v1/payments/{booking_id}.
   */
  async getBookingPayment(bookingId: string): Promise<PaymentResponse> {
    const response = await apiClient.get<PaymentResponse>(`/payments/${bookingId}`);
    return response.data;
  },
};
