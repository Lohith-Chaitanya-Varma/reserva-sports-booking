export interface ValidationErrorDetail {
  loc: Array<string | number>;
  msg: string;
  type: string;
}

export interface RFC9457ProblemDetails {
  type?: string;
  title?: string;
  status?: number;
  detail?: string | ValidationErrorDetail[];
  instance?: string;
  invalid_params?: Record<string, unknown>;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  limit: number;
  pages: number;
}

export interface OffsetPaginatedResponse<T> {
  items: T[];
  total: number;
  skip: number;
  limit: number;
}
