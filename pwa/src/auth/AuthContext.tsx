/** Autenticação de staff: token JWT em localStorage + login/logout. */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  apiFetch,
  clearStoredToken,
  getStoredToken,
  setStoredToken,
} from "../api/client";
import { isTokenFresh, refreshPublicKey, verifyTokenSignature } from "./jwt";
import type { ApiErrorBody, StaffLoginResponse } from "../types";

interface AuthContextValue {
  token: string | null;
  isAuthenticated: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => {
    const stored = getStoredToken();
    if (stored && !isTokenFresh(stored)) {
      clearStoredToken();
      return null;
    }
    return stored;
  });

  const login = useCallback(async (username: string, password: string) => {
    const result = await apiFetch<StaffLoginResponse>(
      "/api/v1/auth/staff/login",
      {
        method: "POST",
        body: { username, password },
      },
    );
    if (!result.ok || !result.data?.token) {
      const body = result.data as ApiErrorBody | null;
      throw new Error(
        body?.detail ??
          "Credenciais inválidas ou servidor inacessível. Verifique o endpoint em Ajustes.",
      );
    }
    setStoredToken(result.data.token);
    setToken(result.data.token);
  }, []);

  const logout = useCallback(() => {
    clearStoredToken();
    setToken(null);
  }, []);

  useEffect(() => {
    if (!token) {
      return;
    }
    void refreshPublicKey().then(async () => {
      if (!(await verifyTokenSignature(token))) {
        logout();
      }
    });
  }, [token, logout]);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      isAuthenticated: token !== null,
      login,
      logout,
    }),
    [token, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth deve ser usado dentro de AuthProvider.");
  }
  return context;
}
