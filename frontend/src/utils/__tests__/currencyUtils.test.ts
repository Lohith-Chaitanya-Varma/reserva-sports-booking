import { describe, expect, it } from 'vitest';
import { formatCurrency } from '@/utils/currencyUtils';

describe('currencyUtils', () => {
  it('formats numeric and decimal string amounts in USD', () => {
    expect(formatCurrency('50.00', 'USD')).toBe('$50.00');
    expect(formatCurrency(125.5, 'USD')).toBe('$125.50');
    expect(formatCurrency('0.00', 'usd')).toBe('$0.00');
  });

  it('falls back safely on invalid currency codes or non-numeric strings', () => {
    expect(formatCurrency('not-a-number', 'USD')).toBe('USD not-a-number');
    expect(formatCurrency(42, 'INVALID')).toBe('INVALID 42.00');
  });
});
