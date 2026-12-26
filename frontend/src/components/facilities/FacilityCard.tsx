import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Clock, Globe, MapPin } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Card, CardContent, CardFooter } from '@/components/ui/Card';
import type { FacilityResponse } from '@/types/facility.types';

export interface FacilityCardProps {
  facility: FacilityResponse;
}

export const FacilityCard: React.FC<FacilityCardProps> = ({ facility }) => {
  const locationParts = [facility.city, facility.country].filter(Boolean).join(', ');

  return (
    <Card className="flex h-full flex-col transition-shadow hover:shadow-md">
      <CardContent className="flex-1 space-y-4">
        <div className="space-y-2">
          <div className="flex flex-wrap gap-1.5">
            {facility.sport_categories.map((sport) => (
              <Badge key={sport} variant="success" className="capitalize">
                {sport}
              </Badge>
            ))}
          </div>

          <h2 className="text-lg font-bold tracking-tight text-slate-900">
            {facility.name}
          </h2>

          {locationParts && (
            <p className="flex items-center gap-1.5 text-sm text-slate-600">
              <MapPin className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
              <span>{locationParts}</span>
            </p>
          )}
        </div>

        <p className="line-clamp-2 text-sm text-slate-600">
          {facility.description || 'Verified multi-court sports venue with instant slot availability.'}
        </p>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 pt-1 text-xs text-slate-500">
          <span className="inline-flex items-center gap-1">
            <Globe className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            {facility.timezone}
          </span>
          <span className="inline-flex items-center gap-1">
            <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            {facility.hold_duration_minutes}m hold window
          </span>
        </div>
      </CardContent>

      <CardFooter>
        <Link
          to={`/facilities/${facility.id}`}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-reserva-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-reserva-500 focus-visible:ring-offset-2"
        >
          View courts &amp; slots
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </CardFooter>
    </Card>
  );
};
