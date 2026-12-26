import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, CalendarCheck, Compass, Search, ShieldCheck } from 'lucide-react';
import { FacilityGrid } from '@/components/facilities/FacilityGrid';
import { COMMON_SPORTS } from '@/components/facilities/FacilityFilters';
import { PageContainer } from '@/components/layout/PageContainer';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Select } from '@/components/ui/Select';
import { useAuth } from '@/hooks/useAuth';
import { useFacilities } from '@/hooks/useFacilities';

export const HomePage: React.FC = () => {
  const { isAuthenticated, user } = useAuth();
  const navigate = useNavigate();
  const [city, setCity] = useState('');
  const [sport, setSport] = useState('');

  const featuredQuery = useFacilities({ page: 1, limit: 3 });

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const params = new URLSearchParams();
    if (city.trim()) params.set('city', city.trim());
    if (sport.trim()) params.set('sport', sport.trim().toLowerCase());
    const qs = params.toString();
    navigate(qs ? `/facilities?${qs}` : '/facilities');
  };

  return (
    <PageContainer className="space-y-12">
      {/* Hero & Search */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-10">
        <div className="max-w-3xl space-y-5">
          <span className="inline-flex items-center rounded-full bg-reserva-100 px-3 py-1 text-xs font-semibold text-reserva-800">
            Smart Sports Facility Platform
          </span>
          <h1 className="text-3xl font-extrabold tracking-tight text-slate-900 sm:text-4xl">
            Discover courts and sports venues with real-time slot availability.
          </h1>
          <p className="text-base text-slate-600">
            Search active facilities by city or sport, inspect weekly operating hours and
            blackout closures, and pick timezone-accurate sessions.
          </p>

          <form
            onSubmit={handleSearch}
            aria-label="Quick facility search"
            className="grid grid-cols-1 gap-3 pt-2 sm:grid-cols-12 sm:items-end"
          >
            <div className="sm:col-span-5">
              <Input
                label="City"
                type="text"
                placeholder="Search by city (e.g. Mumbai)"
                value={city}
                onChange={(e) => setCity(e.target.value)}
              />
            </div>
            <div className="sm:col-span-4">
              <Select
                label="Sport"
                options={COMMON_SPORTS}
                value={sport}
                onChange={(e) => setSport(e.target.value)}
              />
            </div>
            <div className="sm:col-span-3">
              <Button type="submit" className="w-full">
                <Search className="h-4 w-4" aria-hidden="true" />
                Find venues
              </Button>
            </div>
          </form>

          <div className="flex flex-wrap gap-3 pt-1">
            <Link
              to="/facilities"
              className="inline-flex items-center gap-2 text-sm font-semibold text-reserva-700 hover:text-reserva-800"
            >
              <Compass className="h-4 w-4" aria-hidden="true" />
              Explore full directory
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            {isAuthenticated && user ? (
              <Link
                to={
                  user.role === 'customer'
                    ? '/my-bookings'
                    : user.role === 'owner'
                      ? '/owner'
                      : '/admin'
                }
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-700 hover:text-slate-900"
              >
                <CalendarCheck className="h-4 w-4" aria-hidden="true" />
                Open workspace
              </Link>
            ) : (
              <Link
                to="/register"
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-700 hover:text-slate-900"
              >
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                Create free account
              </Link>
            )}
          </div>
        </div>
      </section>

      {/* Featured Active Venues */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold text-slate-900">Featured Venues</h2>
            <p className="text-sm text-slate-600">
              Browse active sports facilities open for online reservations.
            </p>
          </div>
          <Link
            to="/facilities"
            className="text-sm font-semibold text-reserva-700 hover:text-reserva-800"
          >
            View all &rarr;
          </Link>
        </div>

        <FacilityGrid
          facilities={featuredQuery.data?.items ?? []}
          isLoading={featuredQuery.isLoading}
          error={featuredQuery.error}
          onRetry={() => void featuredQuery.refetch()}
          hasActiveFilters={false}
          onClearFilters={() => navigate('/facilities')}
        />
      </section>
    </PageContainer>
  );
};
