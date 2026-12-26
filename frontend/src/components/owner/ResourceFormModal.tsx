import React, { useEffect, useRef } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Modal } from '@/components/ui/Modal';
import { useToast } from '@/components/ui/Toast';
import { useCreateResource, useUpdateResource } from '@/hooks/useOwnerFacilities';
import { resourceFormSchema, type ResourceFormValues } from '@/schemas/facility.schema';
import type { ResourceResponse } from '@/types/facility.types';
import { parseApiError } from '@/utils/errorUtils';

const DURATION_PRESETS = [30, 45, 60, 90, 120];

export interface ResourceFormModalProps {
  isOpen: boolean;
  facilityId: string;
  facilitySports: string[];
  editingResource: ResourceResponse | null;
  onClose: () => void;
}

export const ResourceFormModal: React.FC<ResourceFormModalProps> = ({
  isOpen,
  facilityId,
  facilitySports,
  editingResource,
  onClose,
}) => {
  const { showToast } = useToast();
  const createMutation = useCreateResource();
  const updateMutation = useUpdateResource();
  const submitLockRef = useRef(false);

  const isEditing = Boolean(editingResource);
  const activeMutation = isEditing ? updateMutation : createMutation;

  const {
    register,
    handleSubmit,
    reset,
    setValue,
    setError,
    watch,
    formState: { errors },
  } = useForm<ResourceFormValues>({
    resolver: zodResolver(resourceFormSchema),
    defaultValues: {
      name: '',
      sport_type: facilitySports[0] ?? '',
      description: '',
      capacity: null,
      slot_duration_minutes: 60,
    },
  });

  useEffect(() => {
    if (!isOpen) return;
    createMutation.reset();
    updateMutation.reset();
    submitLockRef.current = false;

    if (editingResource) {
      reset({
        name: editingResource.name,
        sport_type: editingResource.sport_type,
        description: editingResource.description ?? '',
        capacity: editingResource.capacity,
        slot_duration_minutes: editingResource.slot_duration_minutes,
      });
    } else {
      reset({
        name: '',
        sport_type: facilitySports[0] ?? '',
        description: '',
        capacity: null,
        slot_duration_minutes: 60,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, editingResource?.id]);

  const parsedError = activeMutation.error ? parseApiError(activeMutation.error) : null;

  useEffect(() => {
    if (!parsedError?.fieldErrors) return;
    const allowed: Array<keyof ResourceFormValues> = [
      'name',
      'sport_type',
      'description',
      'capacity',
      'slot_duration_minutes',
    ];
    for (const [field, message] of Object.entries(parsedError.fieldErrors)) {
      if (allowed.includes(field as keyof ResourceFormValues)) {
        setError(field as keyof ResourceFormValues, { type: 'server', message });
      }
    }
  }, [parsedError, setError]);

  const currentSport = watch('sport_type') ?? '';
  const currentDuration = Number(watch('slot_duration_minutes') ?? 0);

  const handleClose = () => {
    if (activeMutation.isPending) return;
    onClose();
  };

  const onSubmit = async (values: ResourceFormValues) => {
    if (submitLockRef.current || activeMutation.isPending) return;
    submitLockRef.current = true;

    try {
      if (editingResource) {
        const updated = await updateMutation.mutateAsync({
          facilityId,
          resourceId: editingResource.id,
          payload: values,
        });
        showToast(`Updated "${updated.name}".`, 'success');
      } else {
        const created = await createMutation.mutateAsync({
          facilityId,
          payload: values,
        });
        showToast(
          `Created "${created.name}". Configure a pricing rule so customers can book slots.`,
          'success'
        );
      }
      onClose();
    } catch {
      // Handled via activeMutation.error
    } finally {
      submitLockRef.current = false;
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleClose}
      title={isEditing ? 'Edit Resource' : 'Add Resource / Court'}
      className="max-w-xl"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        {parsedError && (
          <Alert variant="error" title={parsedError.title || 'Could not save resource'}>
            {parsedError.message}
          </Alert>
        )}

        <Input
          label="Resource / Court Name"
          placeholder="e.g. Court 1 — Indoor Cushion"
          required
          disabled={activeMutation.isPending}
          error={errors.name?.message}
          {...register('name')}
        />

        <div className="space-y-2">
          <Input
            label="Sport Type"
            placeholder="e.g. badminton"
            required
            disabled={activeMutation.isPending}
            error={errors.sport_type?.message}
            {...register('sport_type')}
          />
          {facilitySports.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-slate-500">Venue sports:</span>
              {facilitySports.map((sport) => {
                const selected = currentSport.trim().toLowerCase() === sport;
                return (
                  <button
                    key={sport}
                    type="button"
                    disabled={activeMutation.isPending}
                    onClick={() =>
                      setValue('sport_type', sport, { shouldValidate: true })
                    }
                    className={
                      selected
                        ? 'rounded-full border border-reserva-600 bg-reserva-600 px-2.5 py-0.5 text-xs font-semibold capitalize text-white'
                        : 'rounded-full border border-slate-300 bg-white px-2.5 py-0.5 text-xs font-medium capitalize text-slate-700 hover:bg-slate-100'
                    }
                  >
                    {sport}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Input
            label="Capacity (optional)"
            type="number"
            min={1}
            placeholder="e.g. 4"
            disabled={activeMutation.isPending}
            helperText="Maximum players per session. Leave blank if unlimited."
            error={errors.capacity?.message}
            {...register('capacity')}
          />

          <div className="space-y-2">
            <Input
              label="Slot Duration (minutes)"
              type="number"
              min={1}
              required
              disabled={activeMutation.isPending}
              error={errors.slot_duration_minutes?.message}
              {...register('slot_duration_minutes')}
            />
            <div className="flex flex-wrap gap-1.5">
              {DURATION_PRESETS.map((mins) => (
                <button
                  key={mins}
                  type="button"
                  disabled={activeMutation.isPending}
                  onClick={() =>
                    setValue('slot_duration_minutes', mins, { shouldValidate: true })
                  }
                  className={
                    currentDuration === mins
                      ? 'rounded border border-reserva-600 bg-reserva-50 px-2 py-0.5 text-xs font-semibold text-reserva-800'
                      : 'rounded border border-slate-200 bg-white px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-50'
                  }
                >
                  {mins}m
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="space-y-1.5">
          <label htmlFor="resource-description" className="block text-sm font-medium text-slate-700">
            Description (optional)
          </label>
          <textarea
            id="resource-description"
            rows={2}
            disabled={activeMutation.isPending}
            placeholder="Surface type, lighting, indoor/outdoor notes..."
            className="block w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200 disabled:bg-slate-50"
            {...register('description')}
          />
          {errors.description?.message && (
            <p role="alert" className="text-xs font-medium text-red-600">
              {errors.description.message}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 pt-4">
          <Button
            type="button"
            variant="outline"
            disabled={activeMutation.isPending}
            onClick={handleClose}
          >
            Cancel
          </Button>
          <Button type="submit" isLoading={activeMutation.isPending}>
            {isEditing ? 'Save Resource' : 'Create Resource'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
