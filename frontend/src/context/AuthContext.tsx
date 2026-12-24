import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import type { AuthMeResponse } from "../types/api";
import { AuthContext } from "./useAuth";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthMeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const isMountedRef = useRef(true);
  const logoutLockRef = useRef(false);

  const runFetch = useCallback(async (controller: AbortController) => {
    try {
      const me = await api.getMe(controller.signal);
      if (!controller.signal.aborted && isMountedRef.current) {
        setUser(me);
        setAuthError(null);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      if (controller.signal.aborted || !isMountedRef.current) return;
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setUser(null);
        setAuthError(null);
      } else {
        setAuthError(
          err instanceof ApiError
            ? err.message
            : "無法連線至伺服器以驗證登入狀態，請檢查網路連線後重試。",
        );
      }
    } finally {
      if (!controller.signal.aborted && isMountedRef.current) {
        setLoading(false);
      }
    }
  }, []);

  const refreshUser = useCallback(async () => {
    if (!isMountedRef.current) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setAuthError(null);
    await runFetch(controller);
  }, [runFetch]);

  useEffect(() => {
    isMountedRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;
    api
      .getMe(controller.signal)
      .then((me) => {
        if (!controller.signal.aborted && isMountedRef.current) {
          setUser(me);
          setAuthError(null);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        if (controller.signal.aborted || !isMountedRef.current) return;
        if (
          err instanceof ApiError &&
          (err.status === 401 || err.status === 403)
        ) {
          setUser(null);
          setAuthError(null);
        } else {
          setAuthError(
            err instanceof ApiError
              ? err.message
              : "無法連線至伺服器以驗證登入狀態，請檢查網路連線後重試。",
          );
        }
        setLoading(false);
      });
    return () => {
      isMountedRef.current = false;
      abortRef.current?.abort();
    };
  }, []);

  const logout = useCallback(async () => {
    if (logoutLockRef.current) return;
    logoutLockRef.current = true;
    try {
      await api.logout();
    } catch {
      // Ignore network/401 errors during logout; clear local state regardless.
    } finally {
      if (isMountedRef.current) {
        setUser(null);
        setAuthError(null);
      }
      logoutLockRef.current = false;
      window.location.assign("/login");
    }
  }, []);

  const contextValue = useMemo(
    () => ({ user, loading, authError, refreshUser, logout }),
    [user, loading, authError, refreshUser, logout],
  );

  return (
    <AuthContext.Provider value={contextValue}>
      {children}
    </AuthContext.Provider>
  );
}
