import React from 'react';
import { ConfirmActionModal } from '@/components/owner/ConfirmActionModal';
import { useToast } from '@/components/ui/Toast';
import { useActivateFacility, useDeactivateFacility } from '@/hooks/useOwnerFacilities';
import type { FacilityResponse } from '@/types/facility.types';
import { parseApiError } from '@/utils/errorUtils';

export interface FacilityStatusToggleModalProps {
  facility: FacilityResponse | null;
  onClose: () => void;
}

export const FacilityStatusToggleModal: React.FC<FacilityStatusToggleModalProps> = ({
  facility,
  onClose,
}) => {
  const { showToast } = useToast();
  const activateMutation = useActivateFacility();
  const deactivateMutation = useDeactivateFacility();

  const isDeactivating = Boolean(facility?.is_active);
  const activeMutation = isDeactivating ? deactivateMutation : activateMutation;
  const errorMessage = activeMutation.error
    ? parseApiError(activeMutation.error).message
    : null;

  const handleConfirm = async () => {
    if (!facility) return;
    try {
      if (facility.is_active) {
        await deactivateMutation.mutateAsync(facility.id);
        showToast(
          `${facility.name} deactivated. All child courts were also deactivated.`,
          'info'
        );
      } else {
        await activateMutation.mutateAsync(facility.id);
        showToast(
          `${facility.name} reactivated. Reactivate individual courts under Resources.`,
          'success'
        );
      }
      onClose();
    } catch {
      // Displayed inside ConfirmActionModal
    }
  };

  return (
    <ConfirmActionModal
      isOpen={Boolean(facility)}
      onClose={() => {
        activateMutation.reset();
        deactivateMutation.reset();
        onClose();
      }}
      onConfirm={handleConfirm}
      title={isDeactivating ? 'Deactivate Facility' : 'Reactivate Facility'}
      description={
        isDeactivating
          ? `Are you sure you want to deactivate "${facility?.name ?? ''}"? It will no longer appear in the public facility directory.`
          : `Reactivate "${facility?.name ?? ''}" so it can appear in public discovery again?`
      }
      warningText={
        isDeactivating
          ? 'Deactivating this facility also deactivates all of its courts/resources. Existing resources and historical bookings are preserved.'
          : 'Reactivating a facility does not automatically reactivate its child courts/resources. Reactivate individual courts under Resources.'
      }
      confirmLabel={isDeactivating ? 'Deactivate Facility' : 'Reactivate Facility'}
      confirmVariant={isDeactivating ? 'danger' : 'primary'}
      isPending={activeMutation.isPending}
      errorMessage={errorMessage}
    />
  );
};
