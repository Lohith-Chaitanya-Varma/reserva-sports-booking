import React, { useEffect, useMemo, useRef } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { Copy, Moon, RotateCcw, Save } from 'lucide-react';
import { useFieldArray, useForm } from 'react-hook-form';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardFooter, CardHeader } from '@/components/ui/Card';
import {
  normalizeClockTimeToHms,
  operatingHoursFormSchema,
  type OperatingHoursEntryFormValues,
  type OperatingHoursFormValues,
} from '@/schemas/facility.schema';
import type {
  OperatingHoursEntry,
  OperatingHoursResponse,
  OperatingScheduleMode,
} from '@/types/facility.types';
import { cn } from '@/utils/cn';
import { parseApiError } from '@/utils/errorUtils';

export const WEEKDAY_LABELS = [
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
  'Sunday',
] as const;

export function buildSuggestedDefaultHours(): OperatingHoursEntry[] {
  return Array.from({ length: 7 }, (_, day) => {
    if (day === 6) {
      return {
        day_of_week: day,
        is_closed: true,
        is_24_hours: false,
        open_time: null,
        close_time: null,
      };
    }
    if (day === 5) {
      return {
        day_of_week: day,
        is_closed: false,
        is_24_hours: false,
        open_time: '09:00:00',
        close_time: '22:00:00',
      };
    }
    return {
      day_of_week: day,
      is_closed: false,
      is_24_hours: false,
      open_time: '08:00:00',
      close_time: '22:00:00',
    };
  });
}

export function normalizeHoursFromServer(
  serverHours: OperatingHoursResponse[]
): OperatingHoursEntry[] {
  if (serverHours.length === 0) {
    return buildSuggestedDefaultHours();
  }

  const byDay = new Map(serverHours.map((item) => [item.day_of_week, item]));
  const defaults = buildSuggestedDefaultHours();

  return defaults.map((fallback, day) => {
    const saved = byDay.get(day);
    if (!saved) return fallback;
    return {
      day_of_week: saved.day_of_week,
      is_closed: saved.is_closed,
      is_24_hours: saved.is_24_hours,
      open_time: normalizeClockTimeToHms(saved.open_time),
      close_time: normalizeClockTimeToHms(saved.close_time),
    };
  });
}

function toInputTime(hms: string | null): string {
  if (!hms) return '';
  return hms.slice(0, 5);
}

function getScheduleMode(entry: OperatingHoursEntryFormValues): OperatingScheduleMode {
  if (entry.is_closed) return 'closed';
  if (entry.is_24_hours) return 'all_day_24h';
  if (entry.open_time && entry.close_time && entry.close_time < entry.open_time) {
    return 'overnight';
  }
  return 'daytime';
}

export interface OperatingHoursEditorProps {
  facilityTimezone: string;
  serverHours: OperatingHoursResponse[];
  onSave: (hours: OperatingHoursEntry[]) => Promise<void>;
  isSaving: boolean;
  saveError?: unknown;
}

export const OperatingHoursEditor: React.FC<OperatingHoursEditorProps> = ({
  facilityTimezone,
  serverHours,
  onSave,
  isSaving,
  saveError,
}) => {
  const isUnconfigured = serverHours.length === 0;
  const submitLockRef = useRef(false);

  const baselineHours = useMemo(
    () => normalizeHoursFromServer(serverHours),
    [serverHours]
  );

  const {
    control,
    handleSubmit,
    reset,
    watch,
    setValue,
    formState: { errors, isDirty },
  } = useForm<OperatingHoursFormValues>({
    resolver: zodResolver(operatingHoursFormSchema),
    defaultValues: {
      hours: baselineHours,
    },
  });

  const { fields } = useFieldArray({
    control,
    name: 'hours',
  });

  useEffect(() => {
    reset({ hours: baselineHours });
    submitLockRef.current = false;
  }, [baselineHours, reset]);

  const watchedHours = watch('hours');
  const parsedSaveError = saveError ? parseApiError(saveError) : null;
  const hasUnsavedState = isUnconfigured || isDirty;

  const setDayMode = (index: number, mode: 'closed' | 'all_day_24h' | 'custom') => {
    const current = watchedHours[index];
    if (mode === 'closed') {
      setValue(`hours.${index}.is_closed`, true, { shouldDirty: true, shouldValidate: true });
      setValue(`hours.${index}.is_24_hours`, false, { shouldDirty: true, shouldValidate: true });
      setValue(`hours.${index}.open_time`, null, { shouldDirty: true, shouldValidate: true });
      setValue(`hours.${index}.close_time`, null, { shouldDirty: true, shouldValidate: true });
      return;
    }

    if (mode === 'all_day_24h') {
      setValue(`hours.${index}.is_closed`, false, { shouldDirty: true, shouldValidate: true });
      setValue(`hours.${index}.is_24_hours`, true, { shouldDirty: true, shouldValidate: true });
      setValue(`hours.${index}.open_time`, null, { shouldDirty: true, shouldValidate: true });
      setValue(`hours.${index}.close_time`, null, { shouldDirty: true, shouldValidate: true });
      return;
    }

    setValue(`hours.${index}.is_closed`, false, { shouldDirty: true, shouldValidate: true });
    setValue(`hours.${index}.is_24_hours`, false, { shouldDirty: true, shouldValidate: true });
    setValue(
      `hours.${index}.open_time`,
      current?.open_time || '08:00:00',
      { shouldDirty: true, shouldValidate: true }
    );
    setValue(
      `hours.${index}.close_time`,
      current?.close_time || '22:00:00',
      { shouldDirty: true, shouldValidate: true }
    );
  };

  const applyMondayToWeekdays = () => {
    const monday = watchedHours[0];
    if (!monday) return;
    for (let idx = 1; idx <= 4; idx += 1) {
      setValue(`hours.${idx}.is_closed`, monday.is_closed, {
        shouldDirty: true,
        shouldValidate: true,
      });
      setValue(`hours.${idx}.is_24_hours`, monday.is_24_hours, {
        shouldDirty: true,
        shouldValidate: true,
      });
      setValue(`hours.${idx}.open_time`, monday.open_time, {
        shouldDirty: true,
        shouldValidate: true,
      });
      setValue(`hours.${idx}.close_time`, monday.close_time, {
        shouldDirty: true,
        shouldValidate: true,
      });
    }
  };

  const onSubmit = async (values: OperatingHoursFormValues) => {
    if (submitLockRef.current || isSaving) return;
    submitLockRef.current = true;
    try {
      await onSave(values.hours);
    } finally {
      submitLockRef.current = false;
    }
  };

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="space-y-5" noValidate>
      {isUnconfigured && (
        <Alert variant="warning" title="No operating hours saved yet">
          Suggested default hours are shown below as an unsaved draft. Review or adjust them and
          click <strong>Save Weekly Schedule</strong> to publish bookable slots.
        </Alert>
      )}

      {parsedSaveError && (
        <Alert variant="error" title={parsedSaveError.title || 'Could not save operating hours'}>
          {parsedSaveError.message}
        </Alert>
      )}

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-slate-900">
                Weekly Schedule (Monday – Sunday)
              </h2>
              <Badge variant={hasUnsavedState ? 'warning' : 'success'}>
                {isUnconfigured
                  ? 'Unsaved Suggested Defaults'
                  : isDirty
                    ? 'Unsaved Changes'
                    : 'Saved'}
              </Badge>
            </div>
            <p className="text-xs text-slate-500">
              All open/close times apply in <span className="font-semibold">{facilityTimezone}</span>.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={isSaving}
              onClick={applyMondayToWeekdays}
            >
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
              Copy Monday to Tue–Fri
            </Button>
            {isDirty && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={isSaving}
                onClick={() => reset({ hours: baselineHours })}
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Reset
              </Button>
            )}
          </div>
        </CardHeader>

        <CardContent className="divide-y divide-slate-100 p-0">
          {fields.map((field, index) => {
            const entry = watchedHours[index] ?? baselineHours[index];
            const mode = getScheduleMode(entry);
            const selectorValue = entry.is_closed
              ? 'closed'
              : entry.is_24_hours
                ? 'all_day_24h'
                : 'custom';
            const dayName = WEEKDAY_LABELS[entry.day_of_week] ?? `Day ${entry.day_of_week}`;
            const dayErrors = errors.hours?.[index];
            const rowErrorMessage =
              dayErrors?.open_time?.message ||
              dayErrors?.close_time?.message ||
              dayErrors?.is_24_hours?.message ||
              dayErrors?.message;

            return (
              <div
                key={field.id}
                className={cn(
                  'grid grid-cols-1 gap-3 px-6 py-4 md:grid-cols-12 md:items-center',
                  entry.is_closed && 'bg-slate-50/70'
                )}
              >
                {/* Day Name & Mode Badge */}
                <div className="flex items-center justify-between gap-2 md:col-span-3">
                  <span className="text-sm font-semibold text-slate-900">{dayName}</span>
                  {mode === 'overnight' && (
                    <Badge variant="info" className="gap-1">
                      <Moon className="h-3 w-3" aria-hidden="true" />
                      Overnight
                    </Badge>
                  )}
                  {mode === 'all_day_24h' && <Badge variant="success">24 Hours</Badge>}
                  {mode === 'closed' && <Badge variant="neutral">Closed</Badge>}
                </div>

                {/* Mode Selector */}
                <div className="md:col-span-3">
                  <label htmlFor={`day-mode-${index}`} className="sr-only">
                    {dayName} schedule mode
                  </label>
                  <select
                    id={`day-mode-${index}`}
                    aria-label={`${dayName} schedule mode`}
                    disabled={isSaving}
                    value={selectorValue}
                    onChange={(e) =>
                      setDayMode(index, e.target.value as 'closed' | 'all_day_24h' | 'custom')
                    }
                    className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200 disabled:bg-slate-50"
                  >
                    <option value="custom">Custom hours (Daytime / Overnight)</option>
                    <option value="all_day_24h">Open 24 Hours</option>
                    <option value="closed">Closed</option>
                  </select>
                </div>

                {/* Open & Close Time Inputs */}
                <div className="md:col-span-6">
                  {selectorValue === 'custom' ? (
                    <div className="space-y-1.5">
                      <div className="grid grid-cols-2 gap-3">
                        <div>
                          <label
                            htmlFor={`open-time-${index}`}
                            className="mb-1 block text-xs font-medium text-slate-600"
                          >
                            Opens
                          </label>
                          <input
                            id={`open-time-${index}`}
                            aria-label={`${dayName} open time`}
                            type="time"
                            disabled={isSaving}
                            value={toInputTime(entry.open_time)}
                            onChange={(e) =>
                              setValue(
                                `hours.${index}.open_time`,
                                normalizeClockTimeToHms(e.target.value),
                                { shouldDirty: true, shouldValidate: true }
                              )
                            }
                            className={cn(
                              'block w-full rounded-lg border bg-white px-3 py-1.5 text-sm text-slate-900 focus:outline-none focus:ring-2',
                              dayErrors?.open_time
                                ? 'border-red-400 focus:border-red-500 focus:ring-red-200'
                                : 'border-slate-300 focus:border-reserva-500 focus:ring-reserva-200'
                            )}
                          />
                        </div>

                        <div>
                          <label
                            htmlFor={`close-time-${index}`}
                            className="mb-1 block text-xs font-medium text-slate-600"
                          >
                            Closes
                          </label>
                          <input
                            id={`close-time-${index}`}
                            aria-label={`${dayName} close time`}
                            type="time"
                            disabled={isSaving}
                            value={toInputTime(entry.close_time)}
                            onChange={(e) =>
                              setValue(
                                `hours.${index}.close_time`,
                                normalizeClockTimeToHms(e.target.value),
                                { shouldDirty: true, shouldValidate: true }
                              )
                            }
                            className={cn(
                              'block w-full rounded-lg border bg-white px-3 py-1.5 text-sm text-slate-900 focus:outline-none focus:ring-2',
                              dayErrors?.close_time
                                ? 'border-red-400 focus:border-red-500 focus:ring-red-200'
                                : 'border-slate-300 focus:border-reserva-500 focus:ring-reserva-200'
                            )}
                          />
                        </div>
                      </div>

                      {mode === 'overnight' && (
                        <p className="text-xs text-sky-700">
                          Overnight window: closes on the following local day at{' '}
                          {toInputTime(entry.close_time)}.
                        </p>
                      )}
                      {rowErrorMessage && (
                        <p role="alert" className="text-xs font-medium text-red-600">
                          {rowErrorMessage}
                        </p>
                      )}
                    </div>
                  ) : (
                    <p className="text-sm text-slate-500">
                      {selectorValue === 'all_day_24h'
                        ? 'Continuous 24-hour local midnight-to-midnight operation.'
                        : 'Venue is closed all day; no slots generated.'}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
        </CardContent>

        <CardFooter className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-slate-500">
            Saving replaces all 7 days atomically.
          </p>
          <Button type="submit" isLoading={isSaving}>
            <Save className="h-4 w-4" aria-hidden="true" />
            Save Weekly Schedule
          </Button>
        </CardFooter>
      </Card>
    </form>
  );
};
