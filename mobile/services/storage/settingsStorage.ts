import AsyncStorage from '@react-native-async-storage/async-storage';
import { STORAGE_KEYS } from '@/constants/config';
import { logger } from '@/utils/logger';

export const settingsStorage = {
  async getPreferences(): Promise<any> {
    try {
      const data = await AsyncStorage.getItem(STORAGE_KEYS.USER_PREFERENCES);
      return data ? JSON.parse(data) : null;
    } catch (error) {
      console.error('Error getting preferences:', error);
      return null;
    }
  },

  async setPreferences(preferences: any): Promise<void> {
    try {
      await AsyncStorage.setItem(STORAGE_KEYS.USER_PREFERENCES, JSON.stringify(preferences));
    } catch (error) {
      console.error('Error setting preferences:', error);
    }
  },

  async hasSeenWelcome(userId: string): Promise<boolean> {
    try {
      return (await AsyncStorage.getItem(STORAGE_KEYS.WELCOME_SEEN_PREFIX + userId)) === 'true';
    } catch (error) {
      // If storage fails, don't nag with the welcome on every launch
      logger.error('Error reading welcome flag:', error);
      return true;
    }
  },

  async markWelcomeSeen(userId: string): Promise<void> {
    try {
      await AsyncStorage.setItem(STORAGE_KEYS.WELCOME_SEEN_PREFIX + userId, 'true');
    } catch (error) {
      logger.error('Error saving welcome flag:', error);
    }
  },

  async hasAskedPushPermission(): Promise<boolean> {
    try {
      return (await AsyncStorage.getItem(STORAGE_KEYS.PUSH_PERMISSION_ASKED)) === 'true';
    } catch (error) {
      // If storage fails, don't risk asking again and again
      logger.error('Error reading push permission flag:', error);
      return true;
    }
  },

  async markPushPermissionAsked(): Promise<void> {
    try {
      await AsyncStorage.setItem(STORAGE_KEYS.PUSH_PERMISSION_ASKED, 'true');
    } catch (error) {
      logger.error('Error saving push permission flag:', error);
    }
  },

  async getRegisteredPushToken(): Promise<string | null> {
    try {
      return await AsyncStorage.getItem(STORAGE_KEYS.PUSH_TOKEN);
    } catch (error) {
      logger.error('Error reading push token:', error);
      return null;
    }
  },

  async setRegisteredPushToken(token: string): Promise<void> {
    try {
      await AsyncStorage.setItem(STORAGE_KEYS.PUSH_TOKEN, token);
    } catch (error) {
      logger.error('Error saving push token:', error);
    }
  },

  async clearRegisteredPushToken(): Promise<void> {
    try {
      await AsyncStorage.removeItem(STORAGE_KEYS.PUSH_TOKEN);
    } catch (error) {
      logger.error('Error clearing push token:', error);
    }
  },

  async getPendingPushTokenDelete(): Promise<string | null> {
    try {
      return await AsyncStorage.getItem(STORAGE_KEYS.PUSH_TOKEN_PENDING_DELETE);
    } catch (error) {
      logger.error('Error reading pending push token delete:', error);
      return null;
    }
  },

  async setPendingPushTokenDelete(token: string): Promise<void> {
    try {
      await AsyncStorage.setItem(STORAGE_KEYS.PUSH_TOKEN_PENDING_DELETE, token);
    } catch (error) {
      logger.error('Error saving pending push token delete:', error);
    }
  },

  async clearPendingPushTokenDelete(): Promise<void> {
    try {
      await AsyncStorage.removeItem(STORAGE_KEYS.PUSH_TOKEN_PENDING_DELETE);
    } catch (error) {
      logger.error('Error clearing pending push token delete:', error);
    }
  },

  async clearPreferences(): Promise<void> {
    try {
      await AsyncStorage.removeItem(STORAGE_KEYS.USER_PREFERENCES);
    } catch (error) {
      console.error('Error clearing preferences:', error);
    }
  },
};
