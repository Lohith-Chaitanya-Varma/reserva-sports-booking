import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { pricingRulesApi } from '@/api/pricingRules';
import { availabilityKeys } from '@/hooks/useAvailability';
import type {
  PricingRuleCreateRequest,
  PricingRuleResponse,
  PricingRuleUpdateRequest,
} from '@/types/pricing.types';

export const pricingRuleKeys = {
  all: ['pricing-rules'] as const,
  facility: (facilityId: string) => [...pricingRuleKeys.all, facilityId] as const,
  list: (facilityId: string, resourceId: string) =>
    [...pricingRuleKeys.facility(facilityId), resourceId] as const,
};

export function usePricingRules(facilityId?: string, resourceId?: string) {
  return useQuery<PricingRuleResponse[]>({
    queryKey: pricingRuleKeys.list(facilityId ?? '', resourceId ?? ''),
    queryFn: () => pricingRulesApi.listPricingRules(facilityId!, resourceId!),
    enabled: Boolean(facilityId && resourceId),
  });
}

export interface CreatePricingRuleVariables {
  facilityId: string;
  resourceId: string;
  payload: PricingRuleCreateRequest;
}

export function useCreatePricingRule() {
  const queryClient = useQueryClient();

  return useMutation<PricingRuleResponse, Error, CreatePricingRuleVariables>({
    mutationFn: ({ facilityId, resourceId, payload }) =>
      pricingRulesApi.createPricingRule(facilityId, resourceId, payload),
    onSuccess: (_rule, { facilityId, resourceId }) => {
      void queryClient.invalidateQueries({
        queryKey: pricingRuleKeys.list(facilityId, resourceId),
      });
      void queryClient.invalidateQueries({
        queryKey: [...availabilityKeys.all, resourceId],
      });
    },
  });
}

export interface UpdatePricingRuleVariables {
  facilityId: string;
  resourceId: string;
  ruleId: string;
  payload: PricingRuleUpdateRequest;
}

export function useUpdatePricingRule() {
  const queryClient = useQueryClient();

  return useMutation<PricingRuleResponse, Error, UpdatePricingRuleVariables>({
    mutationFn: ({ facilityId, resourceId, ruleId, payload }) =>
      pricingRulesApi.updatePricingRule(facilityId, resourceId, ruleId, payload),
    onSuccess: (_rule, { facilityId, resourceId }) => {
      void queryClient.invalidateQueries({
        queryKey: pricingRuleKeys.list(facilityId, resourceId),
      });
      void queryClient.invalidateQueries({
        queryKey: [...availabilityKeys.all, resourceId],
      });
    },
  });
}

export interface DeletePricingRuleVariables {
  facilityId: string;
  resourceId: string;
  ruleId: string;
}

export function useDeletePricingRule() {
  const queryClient = useQueryClient();

  return useMutation<void, Error, DeletePricingRuleVariables>({
    mutationFn: ({ facilityId, resourceId, ruleId }) =>
      pricingRulesApi.deletePricingRule(facilityId, resourceId, ruleId),
    onSuccess: (_void, { facilityId, resourceId }) => {
      void queryClient.invalidateQueries({
        queryKey: pricingRuleKeys.list(facilityId, resourceId),
      });
      void queryClient.invalidateQueries({
        queryKey: [...availabilityKeys.all, resourceId],
      });
    },
  });
}
