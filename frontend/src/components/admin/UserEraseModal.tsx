import React, { useRef } from 'react';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Modal } from '@/components/ui/Modal';
import { useToast } from '@/components/ui/Toast';
import { useEraseAdminUser } from '@/hooks/useAdmin';
import type { UserResponse } from '@/types/auth.types';
import { parseApiError } from '@/utils/errorUtils';

export interface UserEraseModalProps {
  user: UserResponse | null;
  currentAdminId?: string;
  onClose: () => void;
}

export const UserEraseModal: React.FC<UserEraseModalProps> = ({
  user,
  currentAdminId,
  onClose,
}) => {
  const { showToast } = useToast();
  const eraseMutation = useEraseAdminUser();
  const submitLockRef = useRef(false);

  const isSelf = Boolean(user && currentAdminId && user.id === currentAdminId);
  const errorMessage = eraseMutation.error ? parseApiError(eraseMutation.error).message : null;

  const handleClose = () => {
    if (eraseMutation.isPending) return;
    eraseMutation.reset();
    onClose();
  };

  const handleConfirmErase = async () => {
    if (
      !user ||
      isSelf ||
      submitLockRef.current ||
      eraseMutation.isPending
    ) {
      return;
    }

    submitLockRef.current = true;
    try {
      const result = await eraseMutation.mutateAsync(user.id);
      showToast(
        `Pseudonymized "${user.email}". Revoked ${result.tokens_revoked_count} tokens and scrubbed ${result.notes_scrubbed_count} booking notes / ${result.cancellation_reasons_scrubbed_count} cancellation reasons.`,
        'info'
      );
      eraseMutation.reset();
      onClose();
    } catch {
      // Displayed inside modal alert
    } finally {
      submitLockRef.current = false;
    }
  };

  return (
    <Modal isOpen={Boolean(user)} onClose={handleClose} title="Erase & Pseudonymize User PII">
      {user && (
        <div className="space-y-4">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-slate-900">{user.full_name}</p>
              <div className="flex items-center gap-1.5">
                <Badge variant="neutral" className="capitalize">
                  {user.role}
                </Badge>
                <Badge variant={user.is_active ? 'success' : 'neutral'}>
                  {user.is_active ? 'Active' : 'Inactive'}
                </Badge>
              </div>
            </div>
            <p className="mt-1 break-all text-xs text-slate-600">{user.email}</p>
            <p className="mt-1 font-mono text-[11px] text-slate-500">User ID: {user.id}</p>
          </div>

          <Alert variant="warning" title="Irreversible in-place PII pseudonymization">
            <ul className="mt-1 list-disc space-y-1 pl-4 text-xs leading-relaxed">
              <li>
                Replaces the user&apos;s email with{' '}
                <code className="rounded bg-amber-100 px-1">
                  deleted_&lt;uuid&gt;@anonymized.reserva.internal
                </code>{' '}
                and sets full name to <code className="rounded bg-amber-100 px-1">[Deleted User]</code>.
              </li>
              <li>
                Replaces the password hash with an unrecoverable secret, sets the account inactive,
                and revokes all active refresh tokens.
              </li>
              <li>
                Scrubs free-text <code className="rounded bg-amber-100 px-1">notes</code> and{' '}
                <code className="rounded bg-amber-100 px-1">cancellation_reason</code> values on
                linked bookings.
              </li>
              <li>
                Preserves the immutable user UUID and linked relational bookings, payments, payment
                events, and idempotency records for financial and audit integrity. Original PII
                cannot be recovered.
              </li>
            </ul>
          </Alert>

          {isSelf && (
            <Alert variant="error" title="Self-erasure prohibited">
              Administrators cannot erase their own authenticated account.
            </Alert>
          )}

          {errorMessage && (
            <Alert variant="error" title="Erasure failed">
              {errorMessage}
            </Alert>
          )}

          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 pt-4">
            <Button
              type="button"
              variant="outline"
              disabled={eraseMutation.isPending}
              onClick={handleClose}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="danger"
              disabled={isSelf || eraseMutation.isPending}
              isLoading={eraseMutation.isPending}
              onClick={() => void handleConfirmErase()}
            >
              Confirm Pseudonymization &amp; Erasure
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
};
