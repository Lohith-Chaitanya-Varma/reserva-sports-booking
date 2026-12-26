import React from 'react';
import { Badge, type BadgeProps } from '@/components/ui/Badge';
import type { BookingStatus } from '@/types/booking.types';
import type { PaymentStatus } from '@/types/payment.types';

const BOOKING_STATUS_CONFIG: Record<
  BookingStatus,
  { label: string; variant: NonNullable<BadgeProps['variant']> }
> = {
  pending_hold: { label: 'Hold Active', variant: 'info' },
  pending_payment: { label: 'Awaiting Payment', variant: 'warning' },
  confirmed: { label: 'Confirmed', variant: 'success' },
  expired: { label: 'Expired', variant: 'neutral' },
  payment_failed: { label: 'Payment Failed', variant: 'danger' },
  cancelled: { label: 'Cancelled', variant: 'neutral' },
};

const PAYMENT_STATUS_CONFIG: Record<
  PaymentStatus,
  { label: string; variant: NonNullable<BadgeProps['variant']> }
> = {
  pending: { label: 'Pending', variant: 'warning' },
  succeeded: { label: 'Succeeded', variant: 'success' },
  failed: { label: 'Failed', variant: 'danger' },
  disputed: { label: 'Disputed', variant: 'danger' },
  refund_required: { label: 'Refund Required', variant: 'warning' },
  refunded: { label: 'Refunded', variant: 'info' },
};

export const BookingStatusBadge: React.FC<{ status: BookingStatus; className?: string }> = ({
  status,
  className,
}) => {
  const cfg = BOOKING_STATUS_CONFIG[status] ?? { label: status, variant: 'neutral' as const };
  return (
    <Badge variant={cfg.variant} className={className}>
      {cfg.label}
    </Badge>
  );
};

export const PaymentStatusBadge: React.FC<{ status: PaymentStatus; className?: string }> = ({
  status,
  className,
}) => {
  const cfg = PAYMENT_STATUS_CONFIG[status] ?? { label: status, variant: 'neutral' as const };
  return (
    <Badge variant={cfg.variant} className={className}>
      {cfg.label}
    </Badge>
  );
};
