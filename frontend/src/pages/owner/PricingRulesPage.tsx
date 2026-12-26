import React, { useMemo, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  Calendar,
  Clock,
  DollarSign,
  Edit3,
  Layers,
  Moon,
  Plus,
  Trash2,
} from 'lucide-react';
import { ConfirmActionModal } from '@/components/owner/ConfirmActionModal';
import { PricingRuleFormModal } from '@/components/owner/PricingRuleFormModal';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardFooter, CardHeader } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { useToast } from '@/components/ui/Toast';
import { useOwnerFacility, useOwnerFacilityResources } from '@/hooks/useOwnerFacilities';
import { useDeletePricingRule, usePricingRules } from '@/hooks/usePricingRules';
import type { PricingRuleResponse } from '@/types/pricing.types';
import { formatCurrency } from '@/utils/currencyUtils';
import { formatClockTime } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

const WEEKDAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function computeSpecificity(rule: PricingRuleResponse): number {
  const hasTime = rule.start_time !== null ? 1 : 0;
  const hasDays = rule.applies_to_days !== null && rule.applies_to_days.length > 0 ? 1 : 0;
  const hasDate = rule.valid_from !== null || rule.valid_until !== null ? 1 : 0;
  return hasTime * 4 + hasDays * 2 + hasDate;
}

function formatDateBounds(rule: PricingRuleResponse): string {
  if (rule.valid_from && rule.valid_until) {
    return `${rule.valid_from} to ${rule.valid_until}`;
  }
  if (rule.valid_from) return `From ${rule.valid_from}`;
  if (rule.valid_until) return `Until ${rule.valid_until}`;
  return 'All dates';
}

function formatDaysList(days: number[] | null): string {
  if (!days || days.length === 0) return 'Every day';
  return days
    .slice()
    .sort((a, b) => a - b)
    .map((d) => WEEKDAY_NAMES[d] ?? `Day ${d}`)
    .join(', ');
}

export const PricingRulesPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const { showToast } = useToast();

  const [formOpen, setFormOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<PricingRuleResponse | null>(null);
  const [presetBase, setPresetBase] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<PricingRuleResponse | null>(null);
  const deleteLockRef = useRef(false);

  const facilityQuery = useOwnerFacility(id);
  const resourcesQuery = useOwnerFacilityResources(id, {});

  const facility = facilityQuery.data;
  const resources = resourcesQuery.data ?? [];
  const paramResourceId = searchParams.get('resource');

  const selectedResource = useMemo(() => {
    if (resources.length === 0) return null;
    if (paramResourceId) {
      const match = resources.find((r) => r.id === paramResourceId);
      if (match) return match;
    }
    return resources[0];
  }, [resources, paramResourceId]);

  const rulesQuery = usePricingRules(id, selectedResource?.id);
  const deleteMutation = useDeletePricingRule();

  const rules = rulesQuery.data ?? [];
  const unrestrictedRules = useMemo(
    () => rules.filter((r) => computeSpecificity(r) === 0),
    [rules]
  );

  const handleSelectResource = (resourceId: string) => {
    const next = new URLSearchParams(searchParams);
    next.set('resource', resourceId);
    setSearchParams(next, { replace: true });
  };

  const openCreateModal = (useBasePreset = false) => {
    setEditingRule(null);
    setPresetBase(useBasePreset);
    setFormOpen(true);
  };

  const openEditModal = (rule: PricingRuleResponse) => {
    setEditingRule(rule);
    setPresetBase(false);
    setFormOpen(true);
  };

  const handleConfirmDelete = async () => {
    if (!id || !selectedResource || !deleteTarget || deleteLockRef.current || deleteMutation.isPending) {
      return;
    }
    deleteLockRef.current = true;
    try {
      await deleteMutation.mutateAsync({
        facilityId: id,
        resourceId: selectedResource.id,
        ruleId: deleteTarget.id,
      });
      showToast('Pricing rule deleted.', 'info');
      setDeleteTarget(null);
    } catch {
      // Displayed inside ConfirmActionModal
    } finally {
      deleteLockRef.current = false;
    }
  };

  if (facilityQuery.isLoading || resourcesQuery.isLoading) {
    return (
      <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Loading pricing workspace..." />
        <p className="text-sm text-slate-600">Loading facility and resources...</p>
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

  const deleteErrorMessage = deleteMutation.error
    ? parseApiError(deleteMutation.error).message
    : null;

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
                Pricing Rules
              </h1>
              <Badge variant={facility.is_active ? 'success' : 'neutral'}>
                {facility.is_active ? 'Facility Active' : 'Facility Inactive'}
              </Badge>
            </div>
            <p className="text-sm text-slate-600">
              Configure hourly rates (USD) and dynamic schedule overrides for{' '}
              <span className="font-semibold text-slate-800">{facility.name}</span>.
            </p>
          </div>

          {selectedResource && (
            <Button type="button" onClick={() => openCreateModal(false)}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add Pricing Rule
            </Button>
          )}
        </div>
      </div>

      {!facility.is_active && (
        <Alert variant="warning" title="Facility is currently inactive">
          Pricing rules can be configured now, though slots remain hidden until{' '}
          <Link to={`/owner/facilities/${facility.id}`} className="font-semibold underline">
            {facility.name}
          </Link>{' '}
          is reactivated.
        </Alert>
      )}

      {resourcesQuery.error ? (
        <Alert variant="error" title="Could not load resources">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(resourcesQuery.error).message}</span>
            <Button variant="outline" size="sm" onClick={() => void resourcesQuery.refetch()}>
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
              <h2 className="text-lg font-semibold text-slate-900">No resources found</h2>
              <p className="max-w-md text-sm text-slate-600">
                Create at least one court or resource first before configuring hourly pricing rules.
              </p>
            </div>
            <Link
              to={`/owner/facilities/${facility.id}/resources`}
              className="inline-flex items-center gap-2 rounded-lg bg-reserva-600 px-4 py-2 text-sm font-semibold text-white hover:bg-reserva-700"
            >
              Go to Resources
            </Link>
          </CardContent>
        </Card>
      ) : selectedResource ? (
        <>
          {/* Resource Selector & Precedence Explanation */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-5">
              <CardContent className="space-y-2 p-5">
                <label
                  htmlFor="pricing-resource-select"
                  className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
                >
                  Select Resource
                </label>
                <select
                  id="pricing-resource-select"
                  aria-label="Select resource"
                  value={selectedResource.id}
                  onChange={(e) => handleSelectResource(e.target.value)}
                  className="block w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-900 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200"
                >
                  {resources.map((res) => (
                    <option key={res.id} value={res.id}>
                      {res.name} ({res.sport_type} • {res.slot_duration_minutes}m)
                      {res.is_active ? '' : ' [Inactive]'}
                    </option>
                  ))}
                </select>
                <div className="flex flex-wrap items-center gap-2 pt-1 text-xs text-slate-600">
                  <Badge variant={selectedResource.is_active ? 'success' : 'neutral'}>
                    {selectedResource.is_active ? 'Resource Active' : 'Resource Inactive'}
                  </Badge>
                  <span>Slot length: {selectedResource.slot_duration_minutes} mins</span>
                </div>
              </CardContent>
            </Card>

            <Alert variant="info" title="How Pricing Resolution Works" className="lg:col-span-7">
              When multiple rules match a slot in <strong>{facility.timezone}</strong>, the rule
              with the highest <strong>Priority</strong> wins. Ties break by{' '}
              <strong>Specificity</strong> (Time window +4, Weekdays +2, Date bounds +1), then most
              recently updated, then highest rule ID. Slot price ={' '}
              <code>(price_per_hour × {selectedResource.slot_duration_minutes}) ÷ 60</code> in{' '}
              <strong>USD</strong>.
            </Alert>
          </div>

          {!selectedResource.is_active && (
            <Alert variant="warning" title="Selected resource is inactive">
              You can still configure pricing rules while this resource is inactive before
              reactivating it in{' '}
              <Link
                to={`/owner/facilities/${facility.id}/resources`}
                className="font-semibold underline"
              >
                Resources
              </Link>
              .
            </Alert>
          )}

          {/* Rules List */}
          {rulesQuery.isLoading ? (
            <div aria-label="Loading pricing rules" className="space-y-3">
              {Array.from({ length: 2 }).map((_, idx) => (
                <Card key={idx} className="animate-pulse">
                  <CardContent className="space-y-3">
                    <div className="h-5 w-1/3 rounded bg-slate-200" />
                    <div className="h-4 w-2/3 rounded bg-slate-100" />
                  </CardContent>
                </Card>
              ))}
            </div>
          ) : rulesQuery.error ? (
            <Alert variant="error" title="Could not load pricing rules">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <span>{parseApiError(rulesQuery.error).message}</span>
                <Button variant="outline" size="sm" onClick={() => void rulesQuery.refetch()}>
                  Try again
                </Button>
              </div>
            </Alert>
          ) : rules.length === 0 ? (
            <Card>
              <CardContent className="flex flex-col items-center space-y-4 py-12 text-center">
                <div className="flex h-12 w-12 items-center justify-center rounded-full bg-amber-100 text-amber-700">
                  <DollarSign className="h-6 w-6" aria-hidden="true" />
                </div>
                <div className="space-y-1">
                  <h2 className="text-lg font-semibold text-slate-900">
                    No pricing rules configured for {selectedResource.name}
                  </h2>
                  <p className="max-w-md text-sm text-slate-600">
                    Customers cannot book slots without at least one matching pricing rule. Add an
                    unrestricted base hourly rate first, then layer any peak or weekend overrides.
                  </p>
                </div>
                <div className="flex flex-wrap justify-center gap-3">
                  <Button type="button" onClick={() => openCreateModal(true)}>
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    Set Base Hourly Rate
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => openCreateModal(false)}
                  >
                    Add Custom Rule
                  </Button>
                </div>
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-4">
              {unrestrictedRules.length === 0 && (
                <Alert variant="warning" title="No unrestricted fallback rule configured">
                  All existing rules for {selectedResource.name} have date, weekday, or time
                  constraints. Any operating hours outside those rules will fail availability checks
                  until an unrestricted base rule is added.
                </Alert>
              )}

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {rules.map((rule) => {
                  const specificity = computeSpecificity(rule);
                  const isUnrestricted = specificity === 0;
                  const isOvernight = Boolean(
                    rule.start_time && rule.end_time && rule.end_time < rule.start_time
                  );
                  // Match backend pricing_service.py ROUND_HALF_UP quantization to 2 decimals.
                  const hourlyCents = Math.round(Number(rule.price_per_hour) * 100);
                  const perSlotPrice =
                    Math.floor((hourlyCents * selectedResource.slot_duration_minutes + 30) / 60) /
                    100;

                  return (
                    <Card key={rule.id} className="flex flex-col">
                      <CardHeader className="flex items-start justify-between gap-3">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h2 className="text-base font-bold text-slate-900">
                              {rule.name || (isUnrestricted ? 'Base Hourly Rate' : 'Pricing Rule')}
                            </h2>
                            <Badge variant={isUnrestricted ? 'success' : 'info'}>
                              {isUnrestricted ? 'Unrestricted Base Rule' : 'Conditional Rule'}
                            </Badge>
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                            <span>Priority: {rule.priority}</span>
                            <span>&bull;</span>
                            <span>Specificity: {specificity}/7</span>
                          </div>
                        </div>

                        <div className="text-right">
                          <p className="text-lg font-extrabold text-reserva-700">
                            {formatCurrency(rule.price_per_hour, 'USD')}
                            <span className="text-xs font-medium text-slate-500"> / hr</span>
                          </p>
                          <p className="text-xs text-slate-500">
                            {formatCurrency(perSlotPrice, 'USD')} / {selectedResource.slot_duration_minutes}m slot
                          </p>
                        </div>
                      </CardHeader>

                      <CardContent className="flex-1 space-y-2.5 text-sm text-slate-700">
                        <div className="flex items-center gap-2">
                          <Calendar className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                          <span>
                            <span className="font-medium text-slate-900">Dates:</span>{' '}
                            {formatDateBounds(rule)}
                          </span>
                        </div>

                        <div className="flex items-center gap-2">
                          <Layers className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                          <span>
                            <span className="font-medium text-slate-900">Weekdays:</span>{' '}
                            {formatDaysList(rule.applies_to_days)}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <Clock className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                          <span>
                            <span className="font-medium text-slate-900">Hours:</span>{' '}
                            {rule.start_time && rule.end_time
                              ? `${formatClockTime(rule.start_time)} – ${formatClockTime(rule.end_time)}`
                              : 'All operating hours'}
                          </span>
                          {isOvernight && (
                            <Badge variant="info" className="gap-1">
                              <Moon className="h-3 w-3" aria-hidden="true" />
                              Overnight
                            </Badge>
                          )}
                        </div>
                      </CardContent>

                      <CardFooter className="flex items-center justify-end gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => openEditModal(rule)}
                        >
                          <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                          Edit
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            deleteMutation.reset();
                            setDeleteTarget(rule);
                          }}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-red-600" aria-hidden="true" />
                          Delete
                        </Button>
                      </CardFooter>
                    </Card>
                  );
                })}
              </div>
            </div>
          )}

          <PricingRuleFormModal
            isOpen={formOpen}
            facilityId={facility.id}
            facilityTimezone={facility.timezone}
            resourceId={selectedResource.id}
            resourceName={selectedResource.name}
            editingRule={editingRule}
            defaultBasePreset={presetBase}
            onClose={() => setFormOpen(false)}
          />

          <ConfirmActionModal
            isOpen={Boolean(deleteTarget)}
            onClose={() => setDeleteTarget(null)}
            onConfirm={handleConfirmDelete}
            title="Delete Pricing Rule"
            description={`Are you sure you want to delete "${
              deleteTarget?.name || 'this pricing rule'
            }" (${deleteTarget ? formatCurrency(deleteTarget.price_per_hour, 'USD') : ''}/hr)?`}
            warningText="If no other active pricing rule covers a time window, customer availability queries for those hours will fail."
            confirmLabel="Delete Rule"
            confirmVariant="danger"
            isPending={deleteMutation.isPending}
            errorMessage={deleteErrorMessage}
          />
        </>
      ) : null}
    </div>
  );
};
