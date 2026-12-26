import axios from 'axios';
import type { RFC9457ProblemDetails, ValidationErrorDetail } from '@/types/api.types';

export interface ApiErrorOptions {
  message: string;
  status?: number;
  title?: string;
  errorType?: string;
  invalidParams?: Record<string, unknown>;
  fieldErrors?: Record<string, string>;
}

export class ApiError extends Error {
  readonly status?: number;
  readonly title?: string;
  readonly errorType?: string;
  readonly invalidParams?: Record<string, unknown>;
  readonly fieldErrors?: Record<string, string>;

  constructor(options: ApiErrorOptions) {
    super(options.message);
    this.name = 'ApiError';
    this.status = options.status;
    this.title = options.title;
    this.errorType = options.errorType;
    this.invalidParams = options.invalidParams;
    this.fieldErrors = options.fieldErrors;
  }
}

function extractFieldErrors(details: ValidationErrorDetail[]): Record<string, string> {
  const fieldErrors: Record<string, string> = {};
  for (const item of details) {
    const loc = item.loc.filter((part) => part !== 'body');
    const key = loc.length > 0 ? String(loc[loc.length - 1]) : '_form';
    if (!fieldErrors[key]) {
      fieldErrors[key] = item.msg;
    }
  }
  return fieldErrors;
}

export function parseApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }

  if (axios.isAxiosError<RFC9457ProblemDetails>(error)) {
    const status = error.response?.status;
    const data = error.response?.data;

    if (!error.response) {
      return new ApiError({
        message: 'Unable to reach the server. Please check your connection and try again.',
        title: 'Network Error',
      });
    }

    if (data && typeof data === 'object') {
      // FastAPI Pydantic 422 validation array: { detail: [{ loc, msg, type }] }
      if (Array.isArray(data.detail)) {
        const fieldErrors = extractFieldErrors(data.detail);
        const firstMsg = data.detail[0]?.msg || 'Validation failed. Please check your input.';
        return new ApiError({
          message: firstMsg,
          status,
          title: data.title || 'Validation Error',
          errorType: data.type,
          fieldErrors,
        });
      }

      // RFC 9457 Problem Details or HTTPException { detail: "..." }
      if (typeof data.detail === 'string' && data.detail.trim().length > 0) {
        return new ApiError({
          message: data.detail,
          status: data.status ?? status,
          title: data.title,
          errorType: data.type,
          invalidParams: data.invalid_params,
        });
      }
    }

    return new ApiError({
      message: error.message || `Request failed with status ${status ?? 'unknown'}.`,
      status,
    });
  }

  if (error instanceof Error) {
    return new ApiError({ message: error.message });
  }

  return new ApiError({ message: 'An unexpected error occurred.' });
}
