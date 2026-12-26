import React, { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  Clock,
  DollarSign,
  Edit3,
  Layers,
  Plus,
  Power,
  Users,
} from 'lucide-react';
import { ResourceFormModal } from '@/components/owner/ResourceFormModal';
import { ResourceStatusToggleModal } from '@/components/owner/ResourceStatusToggleModal';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardFooter } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { useOwnerFacility, useOwnerFacilityResources } from '@/hooks/useOwnerFacilities';
import type { ResourceResponse } from '@/types/facility.types';
import { cn } from '@/utils/cn';
import { parseApiError } from '@/utils/errorUtils';

type ResourceFilter = 'all' | 'active' | 'inactive';

const FILTER_OPTIONS: Array<{ id: ResourceFilter; label: string; isActive?: boolean }> = [
  { id: 'all', label: 'All Resources' },
  { id: 'active', label: 'Active', isActive: true },
  { id: 'inactive', label: 'Inactive', isActive: false },
];

function isValidResourceFilter(raw: string | null): raw is ResourceFilter {
  return raw === 'all' || raw === 'active' || raw === 'inactive';
}

export const ManageResourcesPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();

  const [formOpen, setFormOpen] = useState(false);
  const [editingResource, setEditingResource] = useState<ResourceResponse | null>(null);
  const [toggleTarget, setToggleTarget] = useState<ResourceResponse | null>(null);

  const rawFilter = searchParams.get('status');
  const statusFilter: ResourceFilter = isValidResourceFilter(rawFilter) ? rawFilter : 'all';
  const selectedOption = FILTER_OPTIONS.find((opt) => opt.id === statusFilter)!;

  const facilityQuery = useOwnerFacility(id);
  const resourcesQuery = useOwnerFacilityResources(id, {
    is_active: selectedOption.isActive,
  });

  const facility = facilityQuery.data;
  const resources = resourcesQuery.data ?? [];

  const handleFilterChange = (nextFilter: ResourceFilter) => {
    const params = new URLSearchParams();
    if (nextFilter !== 'all') params.set('status', nextFilter);
    setSearchParams(params);
  };

  const openCreateModal = () => {
    setEditingResource(null);
    setFormOpen(true);
  };

  const openEditModal = (resource: ResourceResponse) => {
    setEditingResource(resource);
    setFormOpen(true);
  };

  if (facilityQuery.isLoading) {
    return (
      <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Loading facility..." />
        <p className="text-sm text-slate-600">Loading facility details...</p>
      </div>
    );
  }

  if (facilityQuery.error || !facility) {
    const parsed = facilityQuery.error ? parseApiError(facilityQuery.error) : null;
    return (
      <div className="space-y-4">
        <Link
          to="/owner/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to My Facilities
        </Link>
        <Alert variant="error" title="Could not load facility">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parsed?.message ?? 'Facility not found.'}</span>
            <Button variant="outline" size="sm" onClick={() => void facilityQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="space-y-3">
        <Link
          to={`/owner/facilities/${facility.id}`}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to {facility.name}
        </Link>

        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
                Resources &amp; Courts
              </h1>
              <Badge variant={facility.is_active ? 'success' : 'neutral'}>
                {facility.is_active ? 'Facility Active' : 'Facility Inactive'}
              </Badge>
            </div>
            <p className="text-sm text-slate-600">
              Manage courts, pitches, capacities, and slot durations for{' '}
              <span className="font-semibold text-slate-800">{facility.name}</span>.
            </p>
          </div>

          <Button type="button" onClick={openCreateModal}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Resource
          </Button>
        </div>
      </div>

      {/* Inactive Parent Facility Warning */}
      {!facility.is_active && (
        <Alert variant="warning" title="Parent facility is inactive">
          You can still create, edit, or reactivate resources here, but customers cannot view or
          book slots until{' '}
          <Link
            to={`/owner/facilities/${facility.id}`}
            className="font-semibold underline"
          >
            {facility.name}
          </Link>{' '}
          is reactivated.
        </Alert>
      )}

      {/* Filter Tabs */}
      <div
        role="tablist"
        aria-label="Filter resources by status"
        className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3"
      >
        <div className="flex flex-wrap gap-2">
          {FILTER_OPTIONS.map((opt) => {
            const isSelected = statusFilter === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                onClick={() => handleFilterChange(opt.id)}
                className={cn(
                  'rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-reserva-500',
                  isSelected
                    ? 'bg-reserva-600 text-white shadow-sm'
                    : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                )}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        {!resourcesQuery.isLoading && !resourcesQuery.error && (
          <p className="text-xs text-slate-600">
            {resources.length} {resources.length === 1 ? 'resource' : 'resources'}
          </p>
        )}
      </div>

      {/* Resources Content */}
      {resourcesQuery.isLoading ? (
        <div
          aria-label="Loading facility resources"
          className="grid grid-cols-1 gap-4 md:grid-cols-2"
        >
          {Array.from({ length: 2 }).map((_, idx) => (
            <Card key={idx} className="animate-pulse">
              <CardContent className="space-y-3">
                <div className="h-5 w-1/2 rounded bg-slate-200" />
                <div className="h-4 w-1/3 rounded bg-slate-100" />
                <div className="h-8 w-full rounded bg-slate-100" />
              </CardContent>
            </Card>
          ))}
        </div>
      ) : resourcesQuery.error ? (
        <Alert variant="error" title="Could not load resources">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(resourcesQuery.error).message}</span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void resourcesQuery.refetch()}
            >
              Try again
            </Button>
          </div>
        </Alert>
      ) : resources.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center space-y-4 py-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-500">
              <Layers className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h2 className="text-lg font-semibold text-slate-900">
                {statusFilter === 'all'
                  ? 'No resources configured yet'
                  : `No ${statusFilter} resources`}
              </h2>
              <p className="max-w-md text-sm text-slate-600">
                {statusFilter === 'all'
                  ? 'Add bookable courts or pitches to define sport types, capacities, and slot durations.'
                  : 'Try switching resource status filters or add a new resource.'}
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-3">
              {statusFilter !== 'all' && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => handleFilterChange('all')}
                >
                  Show All Resources
                </Button>
              )}
              <Button type="button" onClick={openCreateModal}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                Add Resource
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          {resources.map((resource) => (
            <Card key={resource.id} className="flex flex-col">
              <CardContent className="flex-1 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-lg font-bold text-slate-900">{resource.name}</h2>
                      <Badge variant={resource.is_active ? 'success' : 'neutral'}>
                        {resource.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                    </div>
                    <Badge variant="info" className="capitalize">
                      {resource.sport_type}
                    </Badge>
                  </div>
                </div>

                {resource.description && (
                  <p className="text-sm text-slate-600">{resource.description}</p>
                )}

                <div className="flex flex-wrap items-center gap-4 pt-1 text-xs font-medium text-slate-600">
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    {resource.slot_duration_minutes} min slots
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Users className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    {resource.capacity !== null
                      ? `Capacity: ${resource.capacity} players`
                      : 'Capacity: Not specified'}
                  </span>
                </div>
              </CardContent>

              <CardFooter className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => openEditModal(resource)}
                  >
                    <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                    Edit
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setToggleTarget(resource)}
                  >
                    <Power className="h-3.5 w-3.5" aria-hidden="true" />
                    {resource.is_active ? 'Deactivate' : 'Reactivate'}
                  </Button>
                </div>

                <Link
                  to={`/owner/facilities/${facility.id}/pricing?resource=${resource.id}`}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-reserva-700 hover:text-reserva-800"
                >
                  <DollarSign className="h-3.5 w-3.5" aria-hidden="true" />
                  Pricing Rules
                </Link>
              </CardFooter>
            </Card>
          ))}
        </div>
      )}

      <ResourceFormModal
        isOpen={formOpen}
        facilityId={facility.id}
        facilitySports={facility.sport_categories}
        editingResource={editingResource}
        onClose={() => setFormOpen(false)}
      />

      <ResourceStatusToggleModal
        facilityId={facility.id}
        facilityIsActive={facility.is_active}
        resource={toggleTarget}
        onClose={() => setToggleTarget(null)}
      />
    </div>
  );
};
