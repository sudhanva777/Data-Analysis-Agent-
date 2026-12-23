import React, { useState, useEffect, useCallback } from 'react';
import toast from 'react-hot-toast';
import { api, clearRequests } from '../services/api';

import { AuthContext } from './useAuth';

const STORAGE_KEY = 'insightflow_auth';

function announceChange() {
  try { localStorage.setItem('session-change', String(Date.now())); } catch { /* private mode */ }
}

function extractErrorMessage(error, fallback) {
  if (error?.code === 'ECONNABORTED') return 'The request timed out. Check your connection and try again.';
  const delay = Number(error?.response?.headers?.['retry-after']);
  if (error?.response?.status === 429 && delay > 0) {
    return `Too many attempts. Try again in ${delay} seconds.`;
  }
  if (!error?.response) {
    return 'Cannot reach the server. Please make sure the backend is running.';
  }
  const data = error.response.data;
  if (typeof data?.detail === 'string' && data.detail.trim()) {
    return data.detail;
  }
  if (Array.isArray(data?.details) && data.details.length > 0) {
    const first = data.details[0];
    if (typeof first?.msg === 'string') {
      return first.msg.replace(/^Value error,\s*/i, '');
    }
  }
  if (Array.isArray(data?.detail) && data.detail.length > 0) {
    const first = data.detail[0];
    if (typeof first?.msg === 'string') {
      return first.msg.replace(/^Value error,\s*/i, '');
    }
  }
  if (typeof data?.error === 'string' && data.error.trim()) {
    return data.error;
  }
  return fallback;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const isAuthenticated = Boolean(user);
  const clearSession = useCallback(() => {
    clearRequests();
    toast.remove();
    setUser(null);
  }, []);

  useEffect(() => {
    let active = true;
    try { localStorage.removeItem(STORAGE_KEY); } catch { /* storage disabled */ }
    const onSessionChange = (event) => {
      if (event.key === 'session-change' || event.persisted) {
        clearSession();
        window.location.reload();
      }
    };
    window.addEventListener('storage', onSessionChange);
    window.addEventListener('pageshow', onSessionChange);
    window.addEventListener('auth:unauthorized', clearSession);
    api.getCurrentUser()
      .then(profile => { if (active) setUser(profile); })
      .catch(error => {
        if (active && error?.response?.status !== 401 && error?.code !== 'ERR_CANCELED') {
          toast.error(extractErrorMessage(error, 'Session check failed. Refresh to try again.'));
        }
      })
      .finally(() => { if (active) setIsLoading(false); });
    return () => {
      active = false;
      window.removeEventListener('storage', onSessionChange);
      window.removeEventListener('pageshow', onSessionChange);
      window.removeEventListener('auth:unauthorized', clearSession);
    };
  }, [clearSession]);

  const complete = useCallback(async (attempt, fallback) => {
    try {
      const result = await attempt;
      if (!result?.success || !result.user) return { success: false, error: fallback };
      const profile = await api.getCurrentUser();
      if (profile.id !== result.user.id) return { success: false, error: 'Session mismatch. Please sign in again.' };
      setUser(profile);
      announceChange();
      return { success: true, user: profile };
    } catch (error) {
      if (error?.response?.status === 401 && error.config?.url?.endsWith('/me')) {
        return { success: false, error: 'Session could not be saved. Check cookies and sign in again.' };
      }
      return { success: false, error: extractErrorMessage(error, fallback) };
    }
  }, []);

  const login = useCallback((email, password) =>
    complete(api.login(email.trim(), password), 'Invalid email or password'), [complete]);
  const register = useCallback((name, email, password) =>
    complete(api.register(name.trim(), email.trim(), password), 'Registration failed'), [complete]);

  const logout = useCallback(async () => {
    await api.logout();
    announceChange();
    clearSession();
  }, [clearSession]);

  const updateUser = useCallback(updates => setUser(prev => prev && { ...prev, ...updates }), []);
  const refreshUser = useCallback(async () => {
    try {
      const profile = await api.getCurrentUser();
      setUser(profile);
      return { success: true, user: profile };
    } catch (error) {
      return { success: false, error: extractErrorMessage(error, 'Could not refresh user profile') };
    }
  }, []);

  const value = {
    user,
    isAuthenticated,
    isLoading,
    login,
    register,
    logout,
    updateUser,
    refreshUser,
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}

