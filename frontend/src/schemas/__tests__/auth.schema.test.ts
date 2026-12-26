import { describe, expect, it } from 'vitest';
import {
  getUtf8ByteLength,
  loginSchema,
  passwordPolicySchema,
  registerSchema,
} from '@/schemas/auth.schema';
import { cancelBookingSchema, createBookingHoldSchema } from '@/schemas/booking.schema';

describe('auth.schema', () => {
  it('accepts valid 8-72 byte passwords and rejects under-length or UTF-8 >72 byte passwords', () => {
    expect(passwordPolicySchema.safeParse('SecurePass1!').success).toBe(true);
    expect(passwordPolicySchema.safeParse('A'.repeat(72)).success).toBe(true);
    expect(passwordPolicySchema.safeParse('Short1!').success).toBe(false);
    expect(passwordPolicySchema.safeParse('A'.repeat(73)).success).toBe(false);

    // 25 Euro symbols = 25 chars but 75 UTF-8 bytes (>72 bytes -> must reject!)
    const multiByteOverflow = '€'.repeat(25);
    expect(multiByteOverflow.length).toBe(25);
    expect(getUtf8ByteLength(multiByteOverflow)).toBe(75);
    const res = passwordPolicySchema.safeParse(multiByteOverflow);
    expect(res.success).toBe(false);
  });

  it('validates login and register schemas including confirmPassword and role boundary', () => {
    expect(
      loginSchema.safeParse({ email: 'user@example.com', password: 'Password123!' }).success
    ).toBe(true);

    const mismatch = registerSchema.safeParse({
      email: 'user@example.com',
      full_name: 'Alice',
      role: 'customer',
      password: 'Password123!',
      confirmPassword: 'DifferentPassword123!',
    });
    expect(mismatch.success).toBe(false);

    const adminAttempt = registerSchema.safeParse({
      email: 'admin@example.com',
      full_name: 'Admin',
      role: 'admin',
      password: 'Password123!',
      confirmPassword: 'Password123!',
    });
    expect(adminAttempt.success).toBe(false);
  });
});

describe('booking.schema', () => {
  it('trims blank notes and cancellation_reason to undefined and enforces max lengths', () => {
    const holdOk = createBookingHoldSchema.parse({ notes: '   ' });
    expect(holdOk.notes).toBeUndefined();

    expect(createBookingHoldSchema.safeParse({ notes: 'x'.repeat(1001) }).success).toBe(false);

    const cancelOk = cancelBookingSchema.parse({ cancellation_reason: '  Changed plans  ' });
    expect(cancelOk.cancellation_reason).toBe('Changed plans');
    expect(cancelBookingSchema.safeParse({ cancellation_reason: 'x'.repeat(501) }).success).toBe(false);
  });
});
