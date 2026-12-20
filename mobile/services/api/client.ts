import axios, { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from 'axios';
import * as Device from 'expo-device';
import { Platform } from 'react-native';
import { API_CONFIG } from '@/constants/config';
import { tokenStorage } from '@/services/storage/tokenStorage';
import { router } from 'expo-router';
import { createRefreshGate } from './refreshGate';

const getDeviceId = (): string => {
  return Device.modelName || Device.osName || 'unknown-device';
};

/**
 * The one refresh path: every 401 awaits the same refresh (see refreshGate.ts). On failure the
 * tokens are cleared and the app goes to login once, then every waiting request rejects.
 */
const refreshGate = createRefreshGate(async () => {
  try {
    const refreshToken = await tokenStorage.getRefreshToken();
    if (!refreshToken) {
      throw new Error('No refresh token available');
    }

    const response = await axios.post(
      `${API_CONFIG.BASE_URL}/auth/refresh`,
      { refresh_token: refreshToken },
      {
        // Without a timeout a hung refresh would hold every waiting request.
        timeout: API_CONFIG.TIMEOUT,
        headers: {
          'X-Device-Id': getDeviceId(),
        },
      }
    );

    const { access_token, refresh_token } = response.data;
    await tokenStorage.setTokens(access_token, refresh_token);
    return access_token as string;
  } catch (refreshError) {
    await tokenStorage.removeAllTokens();
    // Always leave for login. The old canGoBack() check skipped this on a cold start (the tabs
    // are the root, so there is no back), which left a signed-out user on an empty dashboard.
    try {
      router.replace('/(auth)/login');
    } catch {
      // Navigator not mounted yet: the root layout's startup check finds no token and sends
      // the user to login itself.
    }
    throw refreshError;
  }
});

export const apiClient: AxiosInstance = axios.create({
  baseURL: API_CONFIG.BASE_URL,
  timeout: API_CONFIG.TIMEOUT,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor - attach platform, token and device ID
apiClient.interceptors.request.use(
  async (config: InternalAxiosRequestConfig) => {
    // Always sent (register and Google sign-in have no token yet): the backend records it
    // as the account's registration_source.
    config.headers?.set('X-Client-Platform', Platform.OS);
    const token = await tokenStorage.getToken();
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
      config.headers['X-Device-Id'] = getDeviceId();
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor - handle 401 with token refresh
apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

    // Handle 401 Unauthorized - Attempt token refresh
    if (error.response?.status === 401 && !originalRequest._retry) {
      // Don't retry refresh endpoint itself
      if (originalRequest.url?.includes('/auth/refresh')) {
        await tokenStorage.removeAllTokens();
        if (router.canGoBack()) {
          router.replace('/(auth)/login');
        }
        return Promise.reject(error);
      }

      originalRequest._retry = true;

      // Sent with an old token while another request already refreshed: retry with the new one
      // instead of refreshing again (the old refresh token has been rotated away).
      const sentToken = String(originalRequest.headers?.Authorization ?? '').replace(/^Bearer /, '');
      const currentToken = await tokenStorage.getToken();
      if (currentToken && sentToken && currentToken !== sentToken) {
        originalRequest.headers.Authorization = `Bearer ${currentToken}`;
        return apiClient(originalRequest);
      }

      const accessToken = await refreshGate.refresh();
      if (originalRequest.headers) {
        originalRequest.headers.Authorization = `Bearer ${accessToken}`;
      }
      return apiClient(originalRequest);
    }

    return Promise.reject(error);
  }
);
