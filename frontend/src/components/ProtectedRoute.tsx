import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/useAuth";

export function FullscreenSpinner({ label = "載入中..." }: { label?: string }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#1e1f22] text-sm text-[#949ba4]">
      <div className="flex items-center gap-3">
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-[#5865f2] border-t-transparent" />
        <span>{label}</span>
      </div>
    </div>
  );
}

function AuthErrorScreen({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#1e1f22] px-4 text-[#f2f3f5]">
      <div className="w-full max-w-md rounded-2xl border border-rose-500/40 bg-[#2b2d31] p-6 text-center shadow-2xl">
        <h1 className="text-lg font-bold text-[#f2f3f5]">無法驗證登入狀態</h1>
        <p className="mt-2 text-sm leading-relaxed text-rose-200">{message}</p>
        <div className="mt-5 flex items-center justify-center gap-3">
          <button
            type="button"
            onClick={onRetry}
            className="rounded-lg bg-[#5865f2] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#4752c4]"
          >
            重新嘗試
          </button>
        </div>
      </div>
    </div>
  );
}

export function ProtectedRoute({
  children,
  requireDeveloper = false,
}: {
  children: ReactNode;
  requireDeveloper?: boolean;
}) {
  const { user, loading, authError, refreshUser } = useAuth();
  const location = useLocation();

  if (loading) return <FullscreenSpinner label="正在驗證登入狀態..." />;
  if (authError && !user) {
    return (
      <AuthErrorScreen message={authError} onRetry={() => void refreshUser()} />
    );
  }
  if (!user) {
    const nextPath = `${location.pathname}${location.search}`;
    return (
      <Navigate to={`/login?next=${encodeURIComponent(nextPath)}`} replace />
    );
  }
  if (requireDeveloper && !user.is_developer) {
    return <Navigate to="/dashboard" replace />;
  }
  return <>{children}</>;
}
