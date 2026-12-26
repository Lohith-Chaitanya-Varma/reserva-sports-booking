import React, { useEffect, useState } from 'react';
import { Filter, X } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Select } from '@/components/ui/Select';

export const COMMON_SPORTS = [
  { value: '', label: 'All sports' },
  { value: 'tennis', label: 'Tennis' },
  { value: 'padel', label: 'Padel' },
  { value: 'badminton', label: 'Badminton' },
  { value: 'squash', label: 'Squash' },
  { value: 'football', label: 'Football' },
  { value: 'basketball', label: 'Basketball' },
  { value: 'cricket', label: 'Cricket' },
  { value: 'swimming', label: 'Swimming' },
];

export interface FacilityFiltersProps {
  sport: string;
  city: string;
  onApply: (next: { sport: string; city: string }) => void;
  onClear: () => void;
}

export const FacilityFilters: React.FC<FacilityFiltersProps> = ({
  sport,
  city,
  onApply,
  onClear,
}) => {
  const [draftSport, setDraftSport] = useState(sport);
  const [draftCity, setDraftCity] = useState(city);

  useEffect(() => {
    setDraftSport(sport);
    setDraftCity(city);
  }, [sport, city]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onApply({
      sport: draftSport.trim().toLowerCase(),
      city: draftCity.trim(),
    });
  };

  const hasActiveFilters = Boolean(sport || city);

  return (
    <form
      onSubmit={handleSubmit}
      aria-label="Filter facilities"
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-12 sm:items-end">
        <div className="sm:col-span-5">
          <Input
            label="City"
            type="text"
            placeholder="e.g. Bengaluru, Austin, London"
            value={draftCity}
            onChange={(e) => setDraftCity(e.target.value)}
          />
        </div>

        <div className="sm:col-span-4">
          <Select
            label="Sport category"
            options={COMMON_SPORTS}
            value={draftSport}
            onChange={(e) => setDraftSport(e.target.value)}
          />
        </div>

        <div className="flex items-center gap-2 sm:col-span-3">
          <Button type="submit" className="flex-1">
            <Filter className="h-4 w-4" aria-hidden="true" />
            Apply
          </Button>
          {hasActiveFilters && (
            <Button
              type="button"
              variant="outline"
              onClick={onClear}
              aria-label="Clear filters"
            >
              <X className="h-4 w-4" aria-hidden="true" />
              Clear
            </Button>
          )}
        </div>
      </div>
    </form>
  );
};
