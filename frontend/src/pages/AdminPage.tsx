import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Clock,
  Mic,
  Power,
  RefreshCw,
  RotateCw,
  Server,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { Layout } from "../components/Layout";
import { useToast } from "../context/useToast";
import type { AdminCogItem, AdminStatusResponse } from "../types/api";

function formatUptime(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const days = Math.floor(s / 86400);
  const hours = Math.floor((s % 86400) / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  const parts: string[] = [];
  if (days > 0) parts.push(`${days} 天`);
  if (hours > 0 || days > 0) parts.push(`${hours} 小時`);
  if (mins > 0 || hours > 0 || days > 0) parts.push(`${mins} 分`);
  parts.push(`${secs} 秒`);
  return parts.join(" ");
}

export function AdminPage() {
  const toast = useToast();

  const [status, setStatus] = useState<AdminStatusResponse | null>(null);
  const [cogs, setCogs] = useState<AdminCogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [reloadingCogs, setReloadingCogs] = useState<Set<string>>(new Set());
  const [clearingCache, setClearingCache] = useState(false);
  const [restartModalOpen, setRestartModalOpen] = useState(false);
  const [restarting, setRestarting] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const isMountedRef = useRef(true);
  const sessionGenRef = useRef(0);
  const reloadLocksRef = useRef<Set<string>>(new Set());
  const clearCacheLockRef = useRef(false);
  const restartLockRef = useRef(false);

  const fetchStatus = useCallback(
    async (controller: AbortController, gen: number) => {
      try {
        const [statusData, cogsData] = await Promise.all([
          api.getAdminStatus(controller.signal),
          api.listAdminCogs(controller.signal),
        ]);
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setStatus(statusData);
          setCogs(cogsData.cogs);
          setErrorMsg(null);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!isMountedRef.current || sessionGenRef.current !== gen) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "無法取得機器人全域狀態，請稍後再試。";
        setErrorMsg(msg);
        toast.error(msg);
      } finally {
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setLoading(false);
        }
      }
    },
    [toast],
  );

  const triggerReloadStatus = useCallback(() => {
    if (!isMountedRef.current) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const gen = ++sessionGenRef.current;
    setLoading(true);
    setErrorMsg(null);
    void fetchStatus(controller, gen);
  }, [fetchStatus]);

  useEffect(() => {
    isMountedRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;
    const gen = ++sessionGenRef.current;
    void fetchStatus(controller, gen);
    return () => {
      isMountedRef.current = false;
      sessionGenRef.current += 1;
      abortRef.current?.abort();
    };
  }, [fetchStatus]);

  const handleReloadCog = async (cog: AdminCogItem) => {
    if (reloadLocksRef.current.has(cog.name)) return;
    reloadLocksRef.current.add(cog.name);
    setReloadingCogs((prev) => new Set(prev).add(cog.name));
    const actionLabel = cog.loaded ? "重新載入" : "載入";
    try {
      const res = await api.reloadCog(cog.name);
      if (!isMountedRef.current) return;
      toast.success(res.message || `已${actionLabel} ${cog.name}。`);
      triggerReloadStatus();
    } catch (err) {
      if (!isMountedRef.current) return;
      toast.error(
        err instanceof ApiError
          ? err.message
          : `${actionLabel} ${cog.name} 失敗。`,
      );
    } finally {
      reloadLocksRef.current.delete(cog.name);
      if (isMountedRef.current) {
        setReloadingCogs((prev) => {
          const next = new Set(prev);
          next.delete(cog.name);
          return next;
        });
      }
    }
  };

  const handleClearCaches = async () => {
    if (clearCacheLockRef.current) return;
    clearCacheLockRef.current = true;
    setClearingCache(true);
    try {
      const res = await api.clearCaches();
      if (!isMountedRef.current) return;
      toast.success(res.message || "已清除設定快取。");
    } catch (err) {
      if (!isMountedRef.current) return;
      toast.error(
        err instanceof ApiError ? err.message : "清除快取失敗，請稍後再試。",
      );
    } finally {
      clearCacheLockRef.current = false;
      if (isMountedRef.current) {
        setClearingCache(false);
      }
    }
  };

  const handleRestartBot = async () => {
    if (restartLockRef.current) return;
    restartLockRef.current = true;
    setRestarting(true);
    try {
      const res = await api.restartBot();
      if (!isMountedRef.current) return;
      toast.success(res.message || "已送出機器人安全重啟指令。");
      setRestartModalOpen(false);
    } catch (err) {
      if (!isMountedRef.current) return;
      toast.error(
        err instanceof ApiError ? err.message : "觸發重啟失敗，請檢查後端紀錄。",
      );
    } finally {
      restartLockRef.current = false;
      if (isMountedRef.current) {
        setRestarting(false);
      }
    }
  };

  return (
    <Layout pageTitle="開發者全域控制面板">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-[#f2f3f5]">全域機器人狀態</h2>
            <p className="mt-0.5 text-sm text-[#949ba4]">
              此頁面僅限全域開發者存取，用於監控全域運作狀態、熱重載 Cog 與安全重啟。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={loading}
              onClick={triggerReloadStatus}
              className="inline-flex items-center gap-2 rounded-lg bg-[#2b2d31] px-3.5 py-2 text-sm font-medium text-[#f2f3f5] ring-1 ring-[#3f4147] hover:bg-[#35373c] disabled:opacity-50"
            >
              <RefreshCw
                className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
              />
              重新整理
            </button>
            <button
              type="button"
              disabled={clearingCache}
              onClick={() => void handleClearCaches()}
              className="inline-flex items-center gap-2 rounded-lg bg-[#2b2d31] px-3.5 py-2 text-sm font-medium text-[#f2f3f5] ring-1 ring-[#3f4147] hover:bg-[#35373c] disabled:opacity-50"
            >
              <RefreshCw
                className={`h-4 w-4 ${clearingCache ? "animate-spin" : ""}`}
              />
              清除快取
            </button>
            <button
              type="button"
              onClick={() => setRestartModalOpen(true)}
              className="inline-flex items-center gap-2 rounded-lg bg-[#da373c] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#a12828]"
            >
              <Power className="h-4 w-4" />
              安全重啟機器人
            </button>
          </div>
        </div>

        {loading && !status ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[1, 2, 3, 4].map((i) => (
              <div
                key={i}
                className="h-28 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]"
              />
            ))}
          </div>
        ) : errorMsg || !status ? (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-200">
            {errorMsg ?? "無法載入狀態。"}
          </div>
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
                <div className="flex items-center justify-between text-xs text-[#949ba4]">
                  <span>連線狀態</span>
                  <Activity
                    className={`h-4 w-4 ${
                      status.bot_ready ? "text-emerald-400" : "text-rose-400"
                    }`}
                  />
                </div>
                <div className="mt-2 flex items-center gap-2 text-xl font-bold">
                  <span
                    className={`h-2.5 w-2.5 rounded-full ${
                      status.bot_ready ? "bg-emerald-400" : "bg-rose-400"
                    }`}
                  />
                  {status.bot_ready ? "運作中" : "未就緒"}
                </div>
                <div className="mt-1 text-xs text-[#949ba4]">
                  Gateway 延遲：
                  {status.latency_ms !== null
                    ? `${Math.round(status.latency_ms)} ms`
                    : "—"}
                </div>
              </div>

              <div className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
                <div className="flex items-center justify-between text-xs text-[#949ba4]">
                  <span>連續運作時間</span>
                  <Clock className="h-4 w-4 text-amber-400" />
                </div>
                <div className="mt-2 text-lg font-bold text-[#f2f3f5]">
                  {formatUptime(status.uptime_seconds)}
                </div>
                <div className="mt-1 text-xs text-[#949ba4]">
                  自本次啟動以來
                </div>
              </div>

              <div className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
                <div className="flex items-center justify-between text-xs text-[#949ba4]">
                  <span>已加入伺服器</span>
                  <Server className="h-4 w-4 text-sky-400" />
                </div>
                <div className="mt-2 text-2xl font-bold text-[#f2f3f5]">
                  {status.guild_count}
                </div>
                <div className="mt-1 text-xs text-[#949ba4]">
                  活躍 Discord 伺服器總數
                </div>
              </div>

              <div className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
                <div className="flex items-center justify-between text-xs text-[#949ba4]">
                  <span>進行中錄音</span>
                  <Mic className="h-4 w-4 text-rose-400" />
                </div>
                <div className="mt-2 text-2xl font-bold text-[#f2f3f5]">
                  {status.active_recordings.length}
                </div>
                <div className="mt-1 truncate text-xs text-[#949ba4]">
                  {status.active_recordings.length > 0
                    ? `伺服器：${status.active_recordings.join(", ")}`
                    : "目前無進行中的語音錄音"}
                </div>
              </div>
            </div>

            {/* Cogs */}
            <section className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
              <div className="mb-4">
                <h3 className="text-base font-semibold text-[#f2f3f5]">
                  Cog 擴充模組（已載入 {cogs.filter((c) => c.loaded).length} /{" "}
                  {cogs.length}）
                </h3>
                <p className="mt-0.5 text-xs text-[#949ba4]">
                  可針對單一 Cog 執行熱重載，或載入尚未載入／啟動失敗的模組，不影響其他模組與 Web 面板連線。
                </p>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {cogs.map((cog) => {
                  const busy = reloadingCogs.has(cog.name);
                  return (
                    <div
                      key={cog.name}
                      className={`flex items-center justify-between gap-2 rounded-lg border px-3.5 py-2.5 ${
                        cog.loaded
                          ? "border-[#3f4147]/80 bg-[#232428]"
                          : "border-amber-500/40 bg-amber-500/10"
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <span
                          className={`h-2 w-2 shrink-0 rounded-full ${
                            cog.loaded ? "bg-emerald-400" : "bg-amber-400"
                          }`}
                        />
                        <span className="truncate font-mono text-sm text-[#f2f3f5]">
                          {cog.name}
                        </span>
                        {!cog.loaded && (
                          <span className="shrink-0 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-200">
                            未載入
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleReloadCog(cog)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[#35373c] px-2.5 py-1 text-xs font-medium text-[#f2f3f5] transition hover:bg-[#5865f2] hover:text-white disabled:opacity-50"
                      >
                        <RotateCw
                          className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`}
                        />
                        {busy
                          ? cog.loaded
                            ? "重載中"
                            : "載入中"
                          : cog.loaded
                            ? "重新載入"
                            : "載入"}
                      </button>
                    </div>
                  );
                })}
              </div>
            </section>
          </>
        )}
      </div>

      <ConfirmModal
        open={restartModalOpen}
        title="確認安全重啟機器人"
        description={
          <>
            此操作將安全關閉 Discord 機器人與 Web 伺服器並重新啟動整個程序。
            {status && status.active_recordings.length > 0 && (
              <p className="mt-2 font-medium text-amber-300">
                注意：目前仍有 {status.active_recordings.length} 個伺服器正在進行語音錄音，重啟將中斷錄音工作。
              </p>
            )}
          </>
        }
        confirmLabel="確認重啟"
        danger
        loading={restarting}
        onConfirm={() => void handleRestartBot()}
        onCancel={() => setRestartModalOpen(false)}
      />
    </Layout>
  );
}
