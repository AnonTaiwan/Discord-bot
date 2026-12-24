import { Component, lazy, Suspense, type ErrorInfo, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { GuildLayoutRoute } from "./components/GuildLayoutRoute";
import { FullscreenSpinner, ProtectedRoute } from "./components/ProtectedRoute";
import { AuthProvider } from "./context/AuthContext";
import { ToastProvider } from "./context/ToastContext";

const AdminPage = lazy(() =>
  import("./pages/AdminPage").then((m) => ({ default: m.AdminPage })),
);
const GuildCoreConfigPage = lazy(() =>
  import("./pages/GuildCoreConfigPage").then((m) => ({
    default: m.GuildCoreConfigPage,
  })),
);
const GuildEnrichPage = lazy(() =>
  import("./pages/GuildEnrichPage").then((m) => ({
    default: m.GuildEnrichPage,
  })),
);
const GuildLogsPage = lazy(() =>
  import("./pages/GuildLogsPage").then((m) => ({ default: m.GuildLogsPage })),
);
const GuildModulesPage = lazy(() =>
  import("./pages/GuildModulesPage").then((m) => ({
    default: m.GuildModulesPage,
  })),
);
const GuildOverviewPage = lazy(() =>
  import("./pages/GuildOverviewPage").then((m) => ({
    default: m.GuildOverviewPage,
  })),
);
const GuildSelectPage = lazy(() =>
  import("./pages/GuildSelectPage").then((m) => ({
    default: m.GuildSelectPage,
  })),
);
const LoginPage = lazy(() =>
  import("./pages/LoginPage").then((m) => ({ default: m.LoginPage })),
);

interface ErrorBoundaryState {
  hasError: boolean;
}

class ErrorBoundary extends Component<
  { children: ReactNode },
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Unhandled UI error:", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-[#1e1f22] px-4 text-[#f2f3f5]">
          <div className="w-full max-w-md rounded-2xl border border-[#3f4147] bg-[#2b2d31] p-6 text-center shadow-2xl">
            <h1 className="text-lg font-bold text-[#f2f3f5]">
              畫面發生未預期錯誤
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-[#b5bac1]">
              頁面渲染時發生異常，請重新整理頁面或返回伺服器清單。
            </p>
            <div className="mt-5 flex items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="rounded-lg bg-[#5865f2] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#4752c4]"
              >
                重新整理
              </button>
              <button
                type="button"
                onClick={() => window.location.assign("/dashboard")}
                className="rounded-lg bg-[#35373c] px-4 py-2 text-sm font-medium text-[#f2f3f5] transition hover:bg-[#404249]"
              >
                返回首頁
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <ToastProvider>
          <AuthProvider>
            <Suspense fallback={<FullscreenSpinner />}>
              <Routes>
                <Route path="/login" element={<LoginPage />} />
                <Route
                  path="/dashboard"
                  element={
                    <ProtectedRoute>
                      <GuildSelectPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/guilds/:guildId"
                  element={
                    <ProtectedRoute>
                      <GuildLayoutRoute />
                    </ProtectedRoute>
                  }
                >
                  <Route index element={<GuildOverviewPage />} />
                  <Route path="core" element={<GuildCoreConfigPage />} />
                  <Route path="modules" element={<GuildModulesPage />} />
                  <Route path="enrich" element={<GuildEnrichPage />} />
                  <Route path="logs" element={<GuildLogsPage />} />
                </Route>
                <Route
                  path="/admin"
                  element={
                    <ProtectedRoute requireDeveloper>
                      <AdminPage />
                    </ProtectedRoute>
                  }
                />
                <Route path="/" element={<Navigate to="/dashboard" replace />} />
                <Route path="*" element={<Navigate to="/dashboard" replace />} />
              </Routes>
            </Suspense>
          </AuthProvider>
        </ToastProvider>
      </BrowserRouter>
    </ErrorBoundary>
  );
}
