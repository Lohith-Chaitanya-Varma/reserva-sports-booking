import { apiClient } from './client';
import type { AvailabilityResponse } from '@/types/availability.types';

export const availabilityApi = {
  async getResourceAvailability(
    resourceId: string,
    date: string
  ): Promise<AvailabilityResponse> {
    const response = await apiClient.get<AvailabilityResponse>(
      `/resources/${resourceId}/availability`,
      { params: { date } }
    );
    return response.data;
  },
};
