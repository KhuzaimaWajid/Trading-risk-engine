import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, setAuthToken, setUnauthorizedHandler } from '../../lib/http';
import type { TokenResponse } from '../../types/api';

const STORAGE_KEY = 'tre.token';

interface AuthValue {
  token: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

function loadToken(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null; // storage blocked (private mode): stay signed out
  }
}

function saveToken(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(STORAGE_KEY, token);
    else window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore: the session still works until the tab closes
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => {
    const saved = loadToken();
    setAuthToken(saved);
    return saved;
  });

  const apply = useCallback((next: string | null) => {
    saveToken(next);
    setAuthToken(next);
    setToken(next);
  }, []);

  const signOut = useCallback(() => apply(null), [apply]);

  useEffect(() => {
    setUnauthorizedHandler(signOut);
  }, [signOut]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const res = await api<TokenResponse>('/auth/login', { method: 'POST', body: { email, password } });
      apply(res.access_token);
    },
    [apply],
  );

  const register = useCallback(
    async (email: string, password: string) => {
      const res = await api<TokenResponse>('/auth/register', { method: 'POST', body: { email, password } });
      apply(res.access_token);
    },
    [apply],
  );

  const value = useMemo(() => ({ token, signIn, register, signOut }), [token, signIn, register, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside AuthProvider');
  return value;
}
