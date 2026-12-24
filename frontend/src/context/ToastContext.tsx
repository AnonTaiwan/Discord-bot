import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { ToastContext, type ToastKind } from "./useToast";

interface ToastItem {
  id: number;
  kind: ToastKind;
  message: string;
}

let nextToastId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const timersRef = useRef<Map<number, number>>(new Map());
  const maxCommittedIdRef = useRef(0);

  const dismiss = useCallback((id: number) => {
    const timer = timersRef.current.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const showToast = useCallback(
    (kind: ToastKind, message: string) => {
      const id = nextToastId++;
      setToasts((prev) => [...prev.slice(-4), { id, kind, message }]);
      const timer = window.setTimeout(() => {
        timersRef.current.delete(id);
        dismiss(id);
      }, kind === "error" ? 6000 : 3500);
      timersRef.current.set(id, timer);
    },
    [dismiss],
  );

  useEffect(() => {
    const activeIds = new Set<number>();
    let maxActiveId = maxCommittedIdRef.current;
    for (const item of toasts) {
      activeIds.add(item.id);
      if (item.id > maxActiveId) {
        maxActiveId = item.id;
      }
    }
    maxCommittedIdRef.current = maxActiveId;

    for (const [id, timer] of timersRef.current.entries()) {
      if (id <= maxActiveId && !activeIds.has(id)) {
        window.clearTimeout(timer);
        timersRef.current.delete(id);
      }
    }
  }, [toasts]);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) {
        window.clearTimeout(timer);
      }
      timers.clear();
    };
  }, []);

  const success = useCallback(
    (message: string) => showToast("success", message),
    [showToast],
  );
  const error = useCallback(
    (message: string) => showToast("error", message),
    [showToast],
  );
  const info = useCallback(
    (message: string) => showToast("info", message),
    [showToast],
  );

  const contextValue = useMemo(
    () => ({ showToast, success, error, info }),
    [showToast, success, error, info],
  );

  return (
    <ToastContext.Provider value={contextValue}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-full max-w-md flex-col gap-2"
      >
        {toasts.map((toast) => {
          const styles =
            toast.kind === "success"
              ? "border-emerald-500/40 bg-[#1a2b23] text-emerald-100"
              : toast.kind === "error"
                ? "border-rose-500/40 bg-[#2d1c20] text-rose-100"
                : "border-[#5865f2]/40 bg-[#1f2335] text-indigo-100";
          const Icon =
            toast.kind === "success"
              ? CheckCircle2
              : toast.kind === "error"
                ? AlertCircle
                : Info;
          return (
            <div
              key={toast.id}
              className={`pointer-events-auto flex items-start gap-3 rounded-lg border px-4 py-3 text-sm shadow-xl backdrop-blur ${styles}`}
            >
              <Icon className="mt-0.5 h-4 w-4 shrink-0" />
              <p className="flex-1 leading-relaxed break-words">{toast.message}</p>
              <button
                type="button"
                onClick={() => dismiss(toast.id)}
                className="rounded p-0.5 opacity-70 transition hover:opacity-100"
                aria-label="關閉通知"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}
