export type PaymentStatus =
  | 'pending'
  | 'succeeded'
  | 'failed'
  | 'disputed'
  | 'refund_required'
  | 'refunded';

export interface PaymentInitiateRequest {
  booking_id: string;
}

export interface PaymentInitiateResponse {
  payment_id: string;
  booking_id: string;
  amount: string | number;
  currency: string;
  status: PaymentStatus;
  idempotency_key: string;
}

/**
 * Response contract for GET /api/v1/payments/{booking_id}.
 */
export interface PaymentResponse {
  id: string;
  booking_id: string;
  amount: string | number;
  currency: string;
  status: PaymentStatus;
  idempotency_key: string;
  mock_provider_ref: string | null;
  processed_at: string | null;
  created_at: string;
  updated_at: string;
}

export type PaymentSimulateAction = 'succeeded' | 'failed';

export interface PaymentSimulateRequest {
  booking_id: string;
  action: PaymentSimulateAction;
  failure_reason?: string | null;
}

export interface WebhookIngestResponse {
  status: string;
  event_id?: string | null;
  payment_status?: string | null;
  booking_status?: string | null;
  next_retry_at?: string | null;
  attempts?: number | null;
}

export interface PaymentSimulateResponse {
  event_id: string;
  event_type: string;
  action: PaymentSimulateAction;
  signature_header: string;
  ingestion_result: WebhookIngestResponse;
}
