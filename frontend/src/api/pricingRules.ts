import { apiClient } from './client';
import type {
  PricingRuleCreateRequest,
  PricingRuleResponse,
  PricingRuleUpdateRequest,
} from '@/types/pricing.types';

export const pricingRulesApi = {
  async listPricingRules(facilityId: string, resourceId: string): Promise<PricingRuleResponse[]> {
    const response = await apiClient.get<PricingRuleResponse[]>(
      `/facilities/${facilityId}/resources/${resourceId}/pricing-rules`
    );
    return response.data;
  },

  async createPricingRule(
    facilityId: string,
    resourceId: string,
    payload: PricingRuleCreateRequest
  ): Promise<PricingRuleResponse> {
    const response = await apiClient.post<PricingRuleResponse>(
      `/facilities/${facilityId}/resources/${resourceId}/pricing-rules`,
      payload
    );
    return response.data;
  },

  async updatePricingRule(
    facilityId: string,
    resourceId: string,
    ruleId: string,
    payload: PricingRuleUpdateRequest
  ): Promise<PricingRuleResponse> {
    const response = await apiClient.patch<PricingRuleResponse>(
      `/facilities/${facilityId}/resources/${resourceId}/pricing-rules/${ruleId}`,
      payload
    );
    return response.data;
  },

  async deletePricingRule(
    facilityId: string,
    resourceId: string,
    ruleId: string
  ): Promise<void> {
    await apiClient.delete(
      `/facilities/${facilityId}/resources/${resourceId}/pricing-rules/${ruleId}`
    );
  },
};
