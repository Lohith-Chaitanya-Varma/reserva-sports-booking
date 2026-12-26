import { useEffect, useState } from 'react';
import { formatCountdown, getRemainingSeconds } from '@/utils/dateUtils';

export interface CountdownState {
  remainingSeconds: number;
  formatted: string;
  isExpired: boolean;
  isWarning: boolean;
}

export function useCountdown(
  expiresAtIso: string | null | undefined,
  enabled: boolean = true
): CountdownState {
  const [remainingSeconds, setRemainingSeconds] = useState<number>(() =>
    enabled ? getRemainingSeconds(expiresAtIso ?? null) : 0
  );

  useEffect(() => {
    if (!enabled || !expiresAtIso) {
      setRemainingSeconds(0);
      return;
    }

    const syncRemaining = () => {
      setRemainingSeconds(getRemainingSeconds(expiresAtIso));
    };

    syncRemaining();

    const intervalId = window.setInterval(syncRemaining, 1000);
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        syncRemaining();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);

    return () => {
      window.clearInterval(intervalId);
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [expiresAtIso, enabled]);

  return {
    remainingSeconds,
    formatted: formatCountdown(remainingSeconds),
    isExpired: enabled ? remainingSeconds <= 0 : false,
    isWarning: enabled && remainingSeconds > 0 && remainingSeconds <= 120,
  };
}
