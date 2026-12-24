import { createContext, useContext } from "react";
import type { AuthMeResponse } from "../types/api";

export interface AuthContextValue {
  user: AuthMeResponse | null;
  loading: boolean;
  authError: string | null;
  refreshUser: () => Promise<void>;
  logout: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth 必須在 AuthProvider 內部使用");
  }
  return ctx;
}
