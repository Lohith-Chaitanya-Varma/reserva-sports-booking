import { useQuery } from '@tanstack/react-query';
import { facilitiesApi } from '@/api/facilities';
import type { FacilityListParams } from '@/types/facility.types';

export const facilityKeys = {
  all: ['facilities'] as const,
  lists: () => [...facilityKeys.all, 'list'] as const,
  list: (params: FacilityListParams) => [...facilityKeys.lists(), params] as const,
  details: () => [...facilityKeys.all, 'detail'] as const,
  detail: (facilityId: string) => [...facilityKeys.details(), facilityId] as const,
  resources: (facilityId: string) => [...facilityKeys.detail(facilityId), 'resources'] as const,
  hours: (facilityId: string) => [...facilityKeys.detail(facilityId), 'hours'] as const,
  blackouts: (facilityId: string) => [...facilityKeys.detail(facilityId), 'blackouts'] as const,
};

export function useFacilities(params: FacilityListParams = {}) {
  return useQuery({
    queryKey: facilityKeys.list(params),
    queryFn: () => facilitiesApi.listFacilities(params),
    placeholderData: (prev) => prev,
  });
}

export function useFacility(facilityId?: string) {
  return useQuery({
    queryKey: facilityKeys.detail(facilityId ?? ''),
    queryFn: () => facilitiesApi.getFacility(facilityId!),
    enabled: Boolean(facilityId),
  });
}

export function useFacilityResources(facilityId?: string) {
  return useQuery({
    queryKey: facilityKeys.resources(facilityId ?? ''),
    queryFn: () => facilitiesApi.listFacilityResources(facilityId!),
    enabled: Boolean(facilityId),
  });
}

export function useFacilityHours(facilityId?: string) {
  return useQuery({
    queryKey: facilityKeys.hours(facilityId ?? ''),
    queryFn: () => facilitiesApi.getFacilityHours(facilityId!),
    enabled: Boolean(facilityId),
  });
}

export function useFacilityBlackouts(facilityId?: string) {
  return useQuery({
    queryKey: facilityKeys.blackouts(facilityId ?? ''),
    queryFn: () => facilitiesApi.getFacilityBlackouts(facilityId!),
    enabled: Boolean(facilityId),
  });
}
