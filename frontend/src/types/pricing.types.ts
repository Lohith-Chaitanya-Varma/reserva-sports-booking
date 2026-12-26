/**
 * Pricing rule contracts matching backend app/schemas/pricing_rule.py.
 * Backend currency is standardized to USD.
 */
export interface PricingRuleResponse {
  id: string;
  resource_id: string;
  name: string | null;
  price_per_hour: string | number;
  valid_from: string | null;
  valid_until: string | null;
  applies_to_days: number[] | null;
  start_time: string | null;
  end_time: string | null;
  priority: number;
  updated_at: string;
}

export interface PricingRuleCreateRequest {
  name?: string | null;
  price_per_hour: number | string;
  valid_from?: string | null;
  valid_until?: string | null;
  applies_to_days?: number[] | null;
  start_time?: string | null;
  end_time?: string | null;
  priority: number;
}

export interface PricingRuleUpdateRequest {
  name?: string | null;
  price_per_hour?: number | string;
  valid_from?: string | null;
  valid_until?: string | null;
  applies_to_days?: number[] | null;
  start_time?: string | null;
  end_time?: string | null;
  priority?: number;
}
