import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCountdown } from '@/hooks/useCountdown';

describe('useCountdown', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-27T12:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('computes initial countdown from backend expires_at and ticks down to expiry', () => {
    // 122 seconds remaining -> starts non-warning, enters warning at <= 120s, expires at 0
    const expiresAt = '2026-11-27T12:02:02Z';
    const { result } = renderHook(() => useCountdown(expiresAt, true));

    expect(result.current.remainingSeconds).toBe(122);
    expect(result.current.formatted).toBe('02:02');
    expect(result.current.isWarning).toBe(false);
    expect(result.current.isExpired).toBe(false);

    act(() => {
      vi.advanceTimersByTime(3000);
    });

    expect(result.current.remainingSeconds).toBe(119);
    expect(result.current.formatted).toBe('01:59');
    expect(result.current.isWarning).toBe(true);
    expect(result.current.isExpired).toBe(false);

    act(() => {
      vi.advanceTimersByTime(120_000);
    });

    expect(result.current.remainingSeconds).toBe(0);
    expect(result.current.formatted).toBe('00:00');
    expect(result.current.isExpired).toBe(true);
  });

  it('handles past, null, and disabled countdown states safely', () => {
    const past = renderHook(() => useCountdown('2026-11-27T11:55:00Z', true));
    expect(past.result.current.remainingSeconds).toBe(0);
    expect(past.result.current.isExpired).toBe(true);

    const inactive = renderHook(() => useCountdown('2026-11-27T12:10:00Z', false));
    expect(inactive.result.current.remainingSeconds).toBe(0);
    expect(inactive.result.current.isExpired).toBe(false);

    const missing = renderHook(() => useCountdown(null, true));
    expect(missing.result.current.isExpired).toBe(true);
  });
});
