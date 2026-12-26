import { useQuery } from '@tanstack/react-query';
import { availabilityApi } from '@/api/availability';

export const availabilityKeys = {
  all: ['availability'] as const,
  slot: (resourceId: string, date: string) =>
    [...availabilityKeys.all, resourceId, date] as const,
};

export function useResourceAvailability(resourceId?: string, date?: string) {
  return useQuery({
    queryKey: availabilityKeys.slot(resourceId ?? '', date ?? ''),
    queryFn: () => availabilityApi.getResourceAvailability(resourceId!, date!),
    enabled: Boolean(resourceId && date),
    staleTime: 15_000,
  });
}
