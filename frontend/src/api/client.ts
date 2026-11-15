import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || '/api/v1';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    // Standard RFC 9457 error details extraction
    const errorData = error.response?.data;
    const message = errorData?.detail || error.message || 'An unexpected error occurred';
    return Promise.reject(new Error(message));
  }
);

