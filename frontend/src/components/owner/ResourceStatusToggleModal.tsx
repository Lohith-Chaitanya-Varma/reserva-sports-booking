import React, { useRef } from 'react';
import { ConfirmActionModal } from '@/components/owner/ConfirmActionModal';
import { useToast } from '@/components/ui/Toast';
import { useActivateResource, useDeactivateResource } from '@/hooks/useOwnerFacilities';
import type { ResourceResponse } from '@/types/facility.types';
import { parseApiError } from '@/utils/errorUtils';

export interface ResourceStatusToggleModalProps {
  facilityId: string;
  facilityIsActive: boolean;
  resource: ResourceResponse | null;
  onClose: () => void;
}

export const ResourceStatusToggleModal: React.FC<ResourceStatusToggleModalProps> = ({
  facilityId,
  facilityIsActive,
  resource,
  onClose,
}) => {
  const { showToast } = useToast();
  const activateMutation = useActivateResource();
  const deactivateMutation = useDeactivateResource();
  const submitLockRef = useRef(false);

  const isDeactivating = Boolean(resource?.is_active);
  const activeMutation = isDeactivating ? deactivateMutation : activateMutation;
  const errorMessage = activeMutation.error
    ? parseApiError(activeMutation.error).message
    : null;

  const handleConfirm = async () => {
    if (!resource || submitLockRef.current || activeMutation.isPending) return;
    submitLockRef.current = true;

    try {
      if (resource.is_active) {
        await deactivateMutation.mutateAsync({ facilityId, resourceId: resource.id });
        showToast(
          `${resource.name} deactivated and hidden from public booking.`,
          'info'
        );
      } else {
        await activateMutation.mutateAsync({ facilityId, resourceId: resource.id });
        showToast(`${resource.name} reactivated.`, 'success');
      }
      onClose();
    } catch {
      // Displayed in modal
    } finally {
      submitLockRef.current = false;
    }
  };

  return (
    <ConfirmActionModal
      isOpen={Boolean(resource)}
      onClose={() => {
        activateMutation.reset();
        deactivateMutation.reset();
        onClose();
      }}
      onConfirm={handleConfirm}
      title={isDeactivating ? 'Deactivate Resource' : 'Reactivate Resource'}
      description={
        isDeactivating
          ? `Are you sure you want to deactivate "${resource?.name ?? ''}"?`
          : `Reactivate "${resource?.name ?? ''}"?`
      }
      warningText={
        isDeactivating
          ? 'Deactivated resources are unavailable for public booking. Existing historical bookings and pricing rules are preserved.'
          : facilityIsActive
            ? 'Reactivating this resource makes it available for public slot discovery again (provided operating hours and pricing rules are configured).'
            : 'This resource will become active, but customers still cannot book it while the parent facility remains inactive.'
      }
      confirmLabel={isDeactivating ? 'Deactivate Resource' : 'Reactivate Resource'}
      confirmVariant={isDeactivating ? 'danger' : 'primary'}
      isPending={activeMutation.isPending}
      errorMessage={errorMessage}
    />
  );
};
