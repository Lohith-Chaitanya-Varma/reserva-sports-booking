import React, { useState } from 'react';
import { NavLink, useParams } from 'react-router-dom';
import {
  BarChart3,
  Building2,
  CalendarClock,
  CalendarOff,
  ChevronDown,
  DollarSign,
  LayoutDashboard,
  Layers,
  Menu,
  Plus,
  Settings2,
  X,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import type { FacilityResponse } from '@/types/facility.types';
import { cn } from '@/utils/cn';

export interface SidebarProps {
  facilities: FacilityResponse[];
  isLoadingFacilities: boolean;
  selectedFacilityId?: string;
  onSelectFacility: (facilityId: string) => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  facilities,
  isLoadingFacilities,
  selectedFacilityId,
  onSelectFacility,
}) => {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const { id: routeFacilityId } = useParams<{ id: string }>();

  const activeFacilityId = routeFacilityId || selectedFacilityId || facilities[0]?.id;
  const activeFacility = facilities.find((f) => f.id === activeFacilityId);

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    cn(
      'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
      isActive
        ? 'bg-reserva-50 text-reserva-800 ring-1 ring-reserva-200'
        : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
    );

  const disabledItemClass =
    'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-slate-400 cursor-not-allowed';

  const facilityNavItems = activeFacilityId
    ? [
        {
          to: `/owner/facilities/${activeFacilityId}`,
          label: 'Facility Management',
          icon: Settings2,
          end: true,
        },
        {
          to: `/owner/facilities/${activeFacilityId}/resources`,
          label: 'Resources',
          icon: Layers,
          end: false,
        },
        {
          to: `/owner/facilities/${activeFacilityId}/hours`,
          label: 'Operating Hours',
          icon: CalendarClock,
          end: false,
        },
        {
          to: `/owner/facilities/${activeFacilityId}/blackouts`,
          label: 'Blackout Dates',
          icon: CalendarOff,
          end: false,
        },
        {
          to: `/owner/facilities/${activeFacilityId}/pricing`,
          label: 'Pricing Rules',
          icon: DollarSign,
          end: false,
        },
        {
          to: `/owner/facilities/${activeFacilityId}/analytics`,
          label: 'Analytics',
          icon: BarChart3,
          end: false,
        },
      ]
    : [];

  const sidebarContent = (
    <div className="flex h-full flex-col gap-6">
      {/* Workspace Header */}
      <div className="space-y-2 border-b border-slate-100 pb-4">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Owner Workspace
          </span>
          {activeFacility && (
            <Badge variant={activeFacility.is_active ? 'success' : 'neutral'}>
              {activeFacility.is_active ? 'Active' : 'Inactive'}
            </Badge>
          )}
        </div>

        {/* Active Facility Switcher */}
        <div className="space-y-1.5">
          <label
            htmlFor="owner-facility-switcher"
            className="block text-xs font-medium text-slate-600"
          >
            Selected Facility
          </label>
          <div className="relative">
            <select
              id="owner-facility-switcher"
              aria-label="Selected facility"
              disabled={isLoadingFacilities || facilities.length === 0}
              value={activeFacilityId ?? ''}
              onChange={(e) => {
                if (e.target.value) {
                  onSelectFacility(e.target.value);
                  setMobileNavOpen(false);
                }
              }}
              className="w-full appearance-none rounded-lg border border-slate-300 bg-white py-2 pl-3 pr-8 text-sm font-medium text-slate-900 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400"
            >
              {facilities.length === 0 ? (
                <option value="">
                  {isLoadingFacilities ? 'Loading facilities...' : 'No facilities yet'}
                </option>
              ) : (
                facilities.map((fac) => (
                  <option key={fac.id} value={fac.id}>
                    {fac.name} {fac.is_active ? '' : '(Inactive)'}
                  </option>
                ))
              )}
            </select>
            <ChevronDown
              className="pointer-events-none absolute right-2.5 top-2.5 h-4 w-4 text-slate-400"
              aria-hidden="true"
            />
          </div>
        </div>
      </div>

      {/* Primary Owner Navigation */}
      <nav aria-label="Owner portal navigation" className="flex-1 space-y-6">
        <div className="space-y-1">
          <p className="px-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Overview
          </p>
          <NavLink
            to="/owner"
            end
            className={navLinkClass}
            onClick={() => setMobileNavOpen(false)}
          >
            <LayoutDashboard className="h-4 w-4 shrink-0" aria-hidden="true" />
            Dashboard
          </NavLink>
          <NavLink
            to="/owner/facilities"
            end
            className={navLinkClass}
            onClick={() => setMobileNavOpen(false)}
          >
            <Building2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            Facilities
          </NavLink>
          <NavLink
            to="/owner/facilities/new"
            className={navLinkClass}
            onClick={() => setMobileNavOpen(false)}
          >
            <Plus className="h-4 w-4 shrink-0" aria-hidden="true" />
            New Facility
          </NavLink>
        </div>

        <div className="space-y-1">
          <p className="px-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Selected Venue
          </p>
          {facilityNavItems.length > 0 ? (
            facilityNavItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={navLinkClass}
                  onClick={() => setMobileNavOpen(false)}
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  {item.label}
                </NavLink>
              );
            })
          ) : (
            <>
              <span className={disabledItemClass} aria-disabled="true">
                <Settings2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                Facility Management
              </span>
              <span className={disabledItemClass} aria-disabled="true">
                <Layers className="h-4 w-4 shrink-0" aria-hidden="true" />
                Resources
              </span>
              <span className={disabledItemClass} aria-disabled="true">
                <CalendarClock className="h-4 w-4 shrink-0" aria-hidden="true" />
                Operating Hours
              </span>
              <span className={disabledItemClass} aria-disabled="true">
                <CalendarOff className="h-4 w-4 shrink-0" aria-hidden="true" />
                Blackout Dates
              </span>
              <span className={disabledItemClass} aria-disabled="true">
                <DollarSign className="h-4 w-4 shrink-0" aria-hidden="true" />
                Pricing Rules
              </span>
              <span className={disabledItemClass} aria-disabled="true">
                <BarChart3 className="h-4 w-4 shrink-0" aria-hidden="true" />
                Analytics
              </span>
            </>
          )}
        </div>
      </nav>
    </div>
  );

  return (
    <>
      {/* Mobile Sidebar Toggle Bar */}
      <div className="border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Owner Portal
            </p>
            <p className="truncate text-sm font-semibold text-slate-900">
              {activeFacility?.name ?? 'Workspace Navigation'}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setMobileNavOpen((prev) => !prev)}
            aria-expanded={mobileNavOpen}
            aria-label="Toggle owner sidebar"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {mobileNavOpen ? (
              <>
                <X className="h-4 w-4" aria-hidden="true" />
                Close Menu
              </>
            ) : (
              <>
                <Menu className="h-4 w-4" aria-hidden="true" />
                Owner Menu
              </>
            )}
          </button>
        </div>

        {mobileNavOpen && (
          <div className="mt-4 border-t border-slate-100 pt-4">{sidebarContent}</div>
        )}
      </div>

      {/* Desktop Fixed Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white p-5 lg:block">
        {sidebarContent}
      </aside>
    </>
  );
};
