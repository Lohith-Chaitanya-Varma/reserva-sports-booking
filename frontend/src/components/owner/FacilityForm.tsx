import React, { useEffect, useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { Plus, X } from 'lucide-react';
import { useForm } from 'react-hook-form';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Select } from '@/components/ui/Select';
import { facilityFormSchema, type FacilityFormValues } from '@/schemas/facility.schema';
import type { FacilityResponse } from '@/types/facility.types';
import { getUserTimeZone } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

const SUGGESTED_SPORTS = [
  'badminton',
  'tennis',
  'football',
  'padel',
  'basketball',
  'cricket',
  'squash',
  'pickleball',
];

const COMMON_TIMEZONES = [
  'UTC',
  'Asia/Kolkata',
  'Asia/Singapore',
  'Asia/Dubai',
  'Asia/Tokyo',
  'Europe/London',
  'Europe/Berlin',
  'Europe/Paris',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'Australia/Sydney',
];

export interface FacilityFormProps {
  initialFacility?: FacilityResponse;
  onSubmit: (values: FacilityFormValues) => Promise<void>;
  isSubmitting: boolean;
  submitError?: unknown;
  submitLabel: string;
  onCancel?: () => void;
}

export const FacilityForm: React.FC<FacilityFormProps> = ({
  initialFacility,
  onSubmit,
  isSubmitting,
  submitError,
  submitLabel,
  onCancel,
}) => {
  const detectedTz = getUserTimeZone();
  const initialTz = initialFacility?.timezone || detectedTz || 'UTC';
  const [customSport, setCustomSport] = useState('');

  const timezoneOptions = React.useMemo(() => {
    const unique = new Set([initialTz, detectedTz, ...COMMON_TIMEZONES].filter(Boolean));
    return Array.from(unique).map((tz) => ({ value: tz, label: tz }));
  }, [initialTz, detectedTz]);

  const {
    register,
    handleSubmit,
    watch,
    setValue,
    setError,
    reset,
    formState: { errors },
  } = useForm<FacilityFormValues>({
    resolver: zodResolver(facilityFormSchema),
    defaultValues: {
      name: initialFacility?.name ?? '',
      description: initialFacility?.description ?? '',
      sport_categories: initialFacility?.sport_categories ?? [],
      address_line: initialFacility?.address_line ?? '',
      city: initialFacility?.city ?? '',
      country: initialFacility?.country ?? '',
      phone: initialFacility?.phone ?? '',
      email: initialFacility?.email ?? '',
      timezone: initialTz,
      hold_duration_minutes: initialFacility?.hold_duration_minutes ?? 10,
    },
  });

  useEffect(() => {
    if (!initialFacility) return;
    reset({
      name: initialFacility.name,
      description: initialFacility.description ?? '',
      sport_categories: initialFacility.sport_categories,
      address_line: initialFacility.address_line ?? '',
      city: initialFacility.city ?? '',
      country: initialFacility.country ?? '',
      phone: initialFacility.phone ?? '',
      email: initialFacility.email ?? '',
      timezone: initialFacility.timezone,
      hold_duration_minutes: initialFacility.hold_duration_minutes,
    });
  }, [initialFacility, reset]);

  const parsedSubmitError = submitError ? parseApiError(submitError) : null;

  useEffect(() => {
    if (!parsedSubmitError?.fieldErrors) return;
    const allowedFields: Array<keyof FacilityFormValues> = [
      'name',
      'description',
      'sport_categories',
      'address_line',
      'city',
      'country',
      'phone',
      'email',
      'timezone',
      'hold_duration_minutes',
    ];
    for (const [field, message] of Object.entries(parsedSubmitError.fieldErrors)) {
      if (allowedFields.includes(field as keyof FacilityFormValues)) {
        setError(field as keyof FacilityFormValues, { type: 'server', message });
      }
    }
  }, [parsedSubmitError, setError]);

  const selectedSports = watch('sport_categories') ?? [];

  const addSportCategory = (raw: string) => {
    const clean = raw.trim().toLowerCase();
    if (!clean) return;
    if (!selectedSports.includes(clean)) {
      setValue('sport_categories', [...selectedSports, clean], { shouldValidate: true });
    }
    setCustomSport('');
  };

  const removeSportCategory = (sport: string) => {
    setValue(
      'sport_categories',
      selectedSports.filter((item) => item !== sport),
      { shouldValidate: true }
    );
  };

  const handleCustomSportKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addSportCategory(customSport);
    }
  };

  return (
    <form onSubmit={handleSubmit((values) => onSubmit(values))} className="space-y-6" noValidate>
      {parsedSubmitError && (
        <Alert variant="error" title={parsedSubmitError.title || 'Could not save facility'}>
          {parsedSubmitError.message}
        </Alert>
      )}

      {/* Basic Details */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <Input
            label="Facility Name"
            placeholder="e.g. Smash Badminton Arena"
            required
            disabled={isSubmitting}
            error={errors.name?.message}
            {...register('name')}
          />
        </div>

        <div className="sm:col-span-2 space-y-1.5">
          <label htmlFor="facility-description" className="block text-sm font-medium text-slate-700">
            Description
          </label>
          <textarea
            id="facility-description"
            rows={3}
            disabled={isSubmitting}
            placeholder="Describe amenities, court surfaces, parking, or coaching availability..."
            className="block w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200 disabled:cursor-not-allowed disabled:bg-slate-50"
            {...register('description')}
          />
          {errors.description?.message && (
            <p role="alert" className="text-xs font-medium text-red-600">
              {errors.description.message}
            </p>
          )}
        </div>
      </div>

      {/* Sport Categories */}
      <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
        <div>
          <label htmlFor="custom-sport-input" className="block text-sm font-medium text-slate-700">
            Sport Categories
          </label>
          <p className="text-xs text-slate-500">
            Select from common sports or add your own. At least one sport is required.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {SUGGESTED_SPORTS.map((sport) => {
            const active = selectedSports.includes(sport);
            return (
              <button
                key={sport}
                type="button"
                disabled={isSubmitting}
                aria-pressed={active}
                onClick={() =>
                  active ? removeSportCategory(sport) : addSportCategory(sport)
                }
                className={
                  active
                    ? 'rounded-full border border-reserva-600 bg-reserva-600 px-3 py-1 text-xs font-semibold capitalize text-white shadow-sm'
                    : 'rounded-full border border-slate-300 bg-white px-3 py-1 text-xs font-medium capitalize text-slate-700 hover:bg-slate-100'
                }
              >
                {sport}
              </button>
            );
          })}
        </div>

        <div className="flex flex-col gap-2 sm:flex-row">
          <Input
            id="custom-sport-input"
            type="text"
            placeholder="Add custom sport (e.g. futsal)"
            value={customSport}
            disabled={isSubmitting}
            onChange={(e) => setCustomSport(e.target.value)}
            onKeyDown={handleCustomSportKeyDown}
          />
          <Button
            type="button"
            variant="outline"
            disabled={isSubmitting || !customSport.trim()}
            onClick={() => addSportCategory(customSport)}
            className="shrink-0"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Sport
          </Button>
        </div>

        {selectedSports.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pt-1" aria-label="Selected sports">
            {selectedSports.map((sport) => (
              <Badge key={sport} variant="success" className="gap-1.5 capitalize">
                {sport}
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => removeSportCategory(sport)}
                  aria-label={`Remove ${sport}`}
                  className="rounded-full p-0.5 hover:bg-reserva-200"
                >
                  <X className="h-3 w-3" aria-hidden="true" />
                </button>
              </Badge>
            ))}
          </div>
        )}

        {errors.sport_categories?.message && (
          <p role="alert" className="text-xs font-medium text-red-600">
            {errors.sport_categories.message}
          </p>
        )}
      </div>

      {/* Location & Contact */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <Input
            label="Street Address"
            placeholder="e.g. 100 Court Way"
            disabled={isSubmitting}
            error={errors.address_line?.message}
            {...register('address_line')}
          />
        </div>
        <Input
          label="City"
          placeholder="e.g. Bengaluru"
          disabled={isSubmitting}
          error={errors.city?.message}
          {...register('city')}
        />
        <Input
          label="Country"
          placeholder="e.g. India"
          disabled={isSubmitting}
          error={errors.country?.message}
          {...register('country')}
        />
        <Input
          label="Contact Phone"
          type="tel"
          placeholder="e.g. +91 98765 43210"
          disabled={isSubmitting}
          error={errors.phone?.message}
          {...register('phone')}
        />
        <Input
          label="Contact Email"
          type="email"
          placeholder="e.g. bookings@venue.com"
          disabled={isSubmitting}
          error={errors.email?.message}
          {...register('email')}
        />
      </div>

      {/* Scheduling & Booking Policy */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Select
          label="Facility Timezone (IANA)"
          options={timezoneOptions}
          disabled={isSubmitting}
          helperText="Operating hours and blackout dates are evaluated in this timezone."
          error={errors.timezone?.message}
          {...register('timezone')}
        />
        <Input
          label="Hold Duration (minutes)"
          type="number"
          min={5}
          max={60}
          disabled={isSubmitting}
          helperText="Minutes a player hold stays reserved before checkout (5–60)."
          error={errors.hold_duration_minutes?.message}
          {...register('hold_duration_minutes')}
        />
      </div>

      {/* Submit Actions */}
      <div className="flex flex-wrap items-center justify-end gap-3 border-t border-slate-100 pt-4">
        {onCancel && (
          <Button type="button" variant="outline" disabled={isSubmitting} onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button type="submit" isLoading={isSubmitting}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
};
