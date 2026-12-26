import React, { useMemo, useState } from 'react';
import { Outlet, useLocation, useNavigate, useParams } from 'react-router-dom';
import { Sidebar } from '@/components/layout/Sidebar';
import { useOwnerFacilities } from '@/hooks/useOwnerFacilities';

export const OwnerLayout: React.FC = () => {
  const { id: routeFacilityId } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();

  const [preferredFacilityId, setPreferredFacilityId] = useState<string | undefined>(undefined);
  const facilitiesQuery = useOwnerFacilities({ page: 1, limit: 100 });
  const facilities = facilitiesQuery.data?.items ?? [];

  const effectiveSelectedId = useMemo(() => {
    if (routeFacilityId) return routeFacilityId;
    if (preferredFacilityId && facilities.some((f) => f.id === preferredFacilityId)) {
      return preferredFacilityId;
    }
    return facilities[0]?.id;
  }, [routeFacilityId, preferredFacilityId, facilities]);

  const handleSelectFacility = (nextId: string) => {
    setPreferredFacilityId(nextId);

    // Preserve current facility sub-section when switching venues
    if (routeFacilityId) {
      const suffixMatch = /^\/owner\/facilities\/[^/]+(\/.*)?$/.exec(location.pathname);
      const subPath = suffixMatch?.[1] ?? '';
      navigate(`/owner/facilities/${nextId}${subPath}`);
    }
  };

  return (
    <div className="mx-auto flex min-h-[calc(100vh-8rem)] w-full max-w-7xl flex-col lg:flex-row">
      <Sidebar
        facilities={facilities}
        isLoadingFacilities={facilitiesQuery.isLoading}
        selectedFacilityId={effectiveSelectedId}
        onSelectFacility={handleSelectFacility}
      />

      <div className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">
        <Outlet />
      </div>
    </div>
  );
};
