import React, { useEffect, useRef } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { Moon } from 'lucide-react';
import { useForm } from 'react-hook-form';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Modal } from '@/components/ui/Modal';
import { useToast } from '@/components/ui/Toast';
import { useCreatePricingRule, useUpdatePricingRule } from '@/hooks/usePricingRules';
import { pricingRuleFormSchema, type PricingRuleFormValues } from '@/schemas/pricing.schema';
import type { PricingRuleResponse } from '@/types/pricing.types';
import { cn } from '@/utils/cn';
import { parseApiError } from '@/utils/errorUtils';

const WEEKDAY_SHORT = [
  { day: 0, label: 'Mon' },
  { day: 1, label: 'Tue' },
  { day: 2, label: 'Wed' },
  { day: 3, label: 'Thu' },
  { day: 4, label: 'Fri' },
  { day: 5, label: 'Sat' },
  { day: 6, label: 'Sun' },
] as const;

function toInputTime(hms: string | null): string {
  if (!hms) return '';
  return hms.slice(0, 5);
}

export interface PricingRuleFormModalProps {
  isOpen: boolean;
  facilityId: string;
  facilityTimezone: string;
  resourceId: string;
  resourceName: string;
  editingRule: PricingRuleResponse | null;
  defaultBasePreset?: boolean;
  onClose: () => void;
}

export const PricingRuleFormModal: React.FC<PricingRuleFormModalProps> = ({
  isOpen,
  facilityId,
  facilityTimezone,
  resourceId,
  resourceName,
  editingRule,
  defaultBasePreset = false,
  onClose,
}) => {
  const { showToast } = useToast();
  const createMutation = useCreatePricingRule();
  const updateMutation = useUpdatePricingRule();
  const submitLockRef = useRef(false);

  const isEditing = Boolean(editingRule);
  const activeMutation = isEditing ? updateMutation : createMutation;

  const {
    register,
    handleSubmit,
    reset,
    watch,
    setValue,
    setError,
    formState: { errors },
  } = useForm<PricingRuleFormValues>({
    resolver: zodResolver(pricingRuleFormSchema),
    defaultValues: {
      name: '',
      price_per_hour: 50,
      valid_from: '',
      valid_until: '',
      applies_to_days: [],
      start_time: '',
      end_time: '',
      priority: 0,
    },
  });

  useEffect(() => {
    if (!isOpen) return;
    createMutation.reset();
    updateMutation.reset();
    submitLockRef.current = false;

    if (editingRule) {
      reset({
        name: editingRule.name ?? '',
        price_per_hour: Number(editingRule.price_per_hour),
        valid_from: editingRule.valid_from ?? '',
        valid_until: editingRule.valid_until ?? '',
        applies_to_days: editingRule.applies_to_days ?? [],
        start_time: toInputTime(editingRule.start_time),
        end_time: toInputTime(editingRule.end_time),
        priority: editingRule.priority,
      });
    } else {
      reset({
        name: defaultBasePreset ? 'Base Hourly Rate' : '',
        price_per_hour: 50,
        valid_from: '',
        valid_until: '',
        applies_to_days: [],
        start_time: '',
        end_time: '',
        priority: 0,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, editingRule?.id, defaultBasePreset]);

  const parsedError = activeMutation.error ? parseApiError(activeMutation.error) : null;

  useEffect(() => {
    if (!parsedError?.fieldErrors) return;
    const allowed: Array<keyof PricingRuleFormValues> = [
      'name',
      'price_per_hour',
      'valid_from',
      'valid_until',
      'applies_to_days',
      'start_time',
      'end_time',
      'priority',
    ];
    for (const [field, message] of Object.entries(parsedError.fieldErrors)) {
      if (allowed.includes(field as keyof PricingRuleFormValues)) {
        setError(field as keyof PricingRuleFormValues, { type: 'server', message });
      }
    }
  }, [parsedError, setError]);

  const selectedDays = watch('applies_to_days') ?? [];
  const startTimeVal = watch('start_time') ?? '';
  const endTimeVal = watch('end_time') ?? '';
  const isOvernightWindow = Boolean(startTimeVal && endTimeVal && endTimeVal < startTimeVal);

  const toggleDay = (day: number) => {
    const next = selectedDays.includes(day)
      ? selectedDays.filter((d) => d !== day)
      : [...selectedDays, day].sort((a, b) => a - b);
    setValue('applies_to_days', next, { shouldValidate: true });
  };

  const handleClose = () => {
    if (activeMutation.isPending) return;
    onClose();
  };

  const onSubmit = async (values: PricingRuleFormValues) => {
    if (submitLockRef.current || activeMutation.isPending) return;
    submitLockRef.current = true;

    try {
      if (editingRule) {
        await updateMutation.mutateAsync({
          facilityId,
          resourceId,
          ruleId: editingRule.id,
          payload: values,
        });
        showToast('Pricing rule updated.', 'success');
      } else {
        await createMutation.mutateAsync({
          facilityId,
          resourceId,
          payload: values,
        });
        showToast('Pricing rule created.', 'success');
      }
      onClose();
    } catch {
      // Displayed via activeMutation.error
    } finally {
      submitLockRef.current = false;
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleClose}
      title={isEditing ? 'Edit Pricing Rule' : 'Create Pricing Rule'}
      className="max-w-xl"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        <p className="text-xs text-slate-600">
          Resource: <span className="font-semibold text-slate-900">{resourceName}</span> &bull;
          Evaluated in <span className="font-semibold text-slate-900">{facilityTimezone}</span>{' '}
          (USD)
        </p>

        {parsedError && (
          <Alert variant="error" title={parsedError.title || 'Could not save pricing rule'}>
            {parsedError.message}
          </Alert>
        )}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-12">
          <div className="sm:col-span-6">
            <Input
              label="Rule Name (optional)"
              placeholder="e.g. Weekend Peak, Base Rate"
              disabled={activeMutation.isPending}
              error={errors.name?.message}
              {...register('name')}
            />
          </div>
          <div className="sm:col-span-3">
            <Input
              label="Price / Hour (USD)"
              type="number"
              step="0.01"
              min="0.01"
              required
              disabled={activeMutation.isPending}
              error={errors.price_per_hour?.message}
              {...register('price_per_hour')}
            />
          </div>
          <div className="sm:col-span-3">
            <Input
              label="Priority"
              type="number"
              step="1"
              min="0"
              required
              disabled={activeMutation.isPending}
              helperText="Higher wins"
              error={errors.priority?.message}
              {...register('priority')}
            />
          </div>
        </div>

        {/* Date Range */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Input
            label="Valid From (optional)"
            type="date"
            disabled={activeMutation.isPending}
            error={errors.valid_from?.message}
            {...register('valid_from')}
          />
          <Input
            label="Valid Until (optional)"
            type="date"
            disabled={activeMutation.isPending}
            error={errors.valid_until?.message}
            {...register('valid_until')}
          />
        </div>

        {/* Applicable Weekdays */}
        <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-medium text-slate-700">
              Applicable Weekdays (optional)
            </span>
            {selectedDays.length > 0 && (
              <button
                type="button"
                disabled={activeMutation.isPending}
                onClick={() => setValue('applies_to_days', [], { shouldValidate: true })}
                className="text-xs font-medium text-slate-600 underline hover:text-slate-900"
              >
                Clear (All days)
              </button>
            )}
          </div>
          <p className="text-xs text-slate-500">
            Leave all unselected to apply every day of the week.
          </p>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Applicable weekdays">
            {WEEKDAY_SHORT.map(({ day, label }) => {
              const active = selectedDays.includes(day);
              return (
                <button
                  key={day}
                  type="button"
                  disabled={activeMutation.isPending}
                  aria-pressed={active}
                  onClick={() => toggleDay(day)}
                  className={cn(
                    'rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors',
                    active
                      ? 'border-reserva-600 bg-reserva-600 text-white shadow-sm'
                      : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-100'
                  )}
                >
                  {label}
                </button>
              );
            })}
          </div>
          {errors.applies_to_days?.message && (
            <p role="alert" className="text-xs font-medium text-red-600">
              {errors.applies_to_days.message}
            </p>
          )}
        </div>

        {/* Time Window */}
        <div className="space-y-2">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Input
              label="Start Time (optional)"
              type="time"
              disabled={activeMutation.isPending}
              error={errors.start_time?.message}
              {...register('start_time')}
            />
            <Input
              label="End Time (optional)"
              type="time"
              disabled={activeMutation.isPending}
              error={errors.end_time?.message}
              {...register('end_time')}
            />
          </div>

          {isOvernightWindow ? (
            <div className="flex items-center gap-2 text-xs text-sky-700">
              <Badge variant="info" className="gap-1">
                <Moon className="h-3 w-3" aria-hidden="true" />
                Overnight window
              </Badge>
              <span>
                Matches slots starting at or after {toInputTime(startTimeVal)} or before{' '}
                {toInputTime(endTimeVal)}.
              </span>
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              Provide both start and end times, or leave both blank to cover all hours.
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
            {isEditing ? 'Save Rule' : 'Create Rule'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
