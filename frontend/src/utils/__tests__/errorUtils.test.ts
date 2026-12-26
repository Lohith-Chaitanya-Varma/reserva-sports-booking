import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it } from 'vitest';
import { ApiError, parseApiError } from '@/utils/errorUtils';

function makeAxiosError(status: number, data: unknown): AxiosError {
  return new AxiosError(
    'Request failed',
    'ERR_BAD_REQUEST',
    undefined,
    undefined,
    {
      status,
      statusText: 'Error',
      headers: new AxiosHeaders(),
      config: { headers: new AxiosHeaders() },
      data,
    }
  );
}

describe('errorUtils', () => {
  it('parses RFC 9457 Problem Details responses', () => {
    const err = makeAxiosError(409, {
      type: 'https://reserva.internal/errors/booking-conflict',
      title: 'Booking Conflict',
      status: 409,
      detail: 'This time slot is no longer available.',
      invalid_params: { slot: '10:00' },
    });

    const parsed = parseApiError(err);
    expect(parsed).toBeInstanceOf(ApiError);
    expect(parsed.status).toBe(409);
    expect(parsed.title).toBe('Booking Conflict');
    expect(parsed.message).toBe('This time slot is no longer available.');
    expect(parsed.errorType).toBe('https://reserva.internal/errors/booking-conflict');
    expect(parsed.invalidParams).toEqual({ slot: '10:00' });
  });

  it('parses HTTPException string detail responses', () => {
    const err = makeAxiosError(401, { detail: 'Invalid credentials.' });
    const parsed = parseApiError(err);
    expect(parsed.status).toBe(401);
    expect(parsed.message).toBe('Invalid credentials.');
  });

  it('parses FastAPI 422 validation error arrays into fieldErrors', () => {
    const err = makeAxiosError(422, {
      detail: [
        {
          loc: ['body', 'email'],
          msg: 'value is not a valid email address',
          type: 'value_error.email',
        },
        {
          loc: ['body', 'password'],
          msg: 'Password cannot exceed 72 UTF-8 bytes',
          type: 'value_error',
        },
      ],
    });

    const parsed = parseApiError(err);
    expect(parsed.status).toBe(422);
    expect(parsed.message).toBe('value is not a valid email address');
    expect(parsed.fieldErrors).toEqual({
      email: 'value is not a valid email address',
      password: 'Password cannot exceed 72 UTF-8 bytes',
    });
  });

  it('handles network errors without response', () => {
    const err = new AxiosError('Network Error', 'ERR_NETWORK');
    const parsed = parseApiError(err);
    expect(parsed.status).toBeUndefined();
    expect(parsed.title).toBe('Network Error');
    expect(parsed.message).toContain('Unable to reach the server');
  });
});
