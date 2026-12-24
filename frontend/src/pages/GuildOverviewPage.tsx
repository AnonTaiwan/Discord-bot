import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Blocks,
  Clock,
  ScrollText,
  Settings,
  Sparkles,
  Users,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../context/useAuth";
import { useGuild } from "../context/useGuild";
import { useToast } from "../context/useToast";
import type { ModuleStatusDTO } from "../types/api";

export function GuildOverviewPage() {
  const { guildId, overview, loading, errorMsg, updateSingleModule } =
    useGuild();
  const { user } = useAuth();
  const toast = useToast();
  const [busyKeys, setBusyKeys] = useState<Set<string>>(new Set());

  const isMountedRef = useRef(true);
  const sessionGenRef = useRef(0);
  const toggleLocksRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    isMountedRef.current = true;
    sessionGenRef.current += 1;
    return () => {
      isMountedRef.current = false;
      sessionGenRef.current += 1;
    };
  }, [guildId]);

  const handleQuickToggle = async (mod: ModuleStatusDTO) => {
    if (!guildId) return;
    const lockKey = `${guildId}:${mod.module_key}`;
    if (toggleLocksRef.current.has(lockKey)) return;
    const gen = sessionGenRef.current;
    toggleLocksRef.current.add(lockKey);
    setBusyKeys((prev) => new Set(prev).add(mod.module_key));

    try {
      const updated = await api.updateGuildModule(guildId, mod.module_key, {
        enabled: !mod.enabled,
        config: mod.config,
      });
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      updateSingleModule(updated);
      toast.success(
        `已${updated.enabled ? "啟用" : "停用"}「${updated.display_name}」模組。`,
      );
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError ? err.message : "更新模組狀態失敗，請重試。",
      );
    } finally {
      toggleLocksRef.current.delete(lockKey);
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setBusyKeys((prev) => {
          const next = new Set(prev);
          next.delete(mod.module_key);
          return next;
        });
      }
    }
  };

  const visibleModules = (overview?.modules ?? []).filter(
    (m) => !m.is_global_dev_only || user?.is_developer,
  );

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-28 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]"
            />
          ))}
        </div>
        <div className="h-64 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]" />
      </div>
    );
  }

  if (errorMsg || !overview) {
    return (
      <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-200">
        {errorMsg ?? "找不到伺服器資料。"}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Stats Cards */}
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="min-w-0 rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
          <div className="flex items-center justify-between text-xs font-medium text-[#949ba4]">
            <span>伺服器成員數</span>
            <Users className="h-4 w-4 shrink-0 text-sky-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-[#f2f3f5]">
            {overview.member_count !== null
              ? overview.member_count.toLocaleString()
              : "—"}
          </div>
          <div className="mt-1 truncate text-xs text-[#949ba4]">
            伺服器 ID：{overview.guild_id}
          </div>
        </div>

        <div className="min-w-0 rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
          <div className="flex items-center justify-between text-xs font-medium text-[#949ba4]">
            <span>已啟用模組</span>
            <Blocks className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-[#f2f3f5]">
            {overview.enabled_module_count}{" "}
            <span className="text-base font-normal text-[#949ba4]">
              / {overview.total_module_count}
            </span>
          </div>
          <div className="mt-1 text-xs text-[#949ba4]">
            隨時可透過下方開關即時啟用或停用
          </div>
        </div>

        <div className="min-w-0 rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
          <div className="flex items-center justify-between text-xs font-medium text-[#949ba4]">
            <span>伺服器時區</span>
            <Clock className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 truncate text-xl font-bold text-[#f2f3f5]">
            {overview.core_config.timezone}
          </div>
          <div className="mt-1 text-xs text-[#949ba4]">
            操作者身分組 {overview.core_config.operator_role_ids.length} 個 ／
            工作人員身分組 {overview.core_config.worker_role_ids.length} 個
          </div>
        </div>
      </div>

      {/* Quick Links */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            to: `/guilds/${guildId}/core`,
            title: "核心頻道與身分組",
            desc: "設定遊樂場、紀錄頻道、時區與權限身分組",
            icon: Settings,
            color: "text-sky-400",
          },
          {
            to: `/guilds/${guildId}/modules`,
            title: "功能模組管理",
            desc: `依分類檢視並細部設定共 ${visibleModules.length} 項功能模組`,
            icon: Blocks,
            color: "text-emerald-400",
          },
          {
            to: `/guilds/${guildId}/enrich`,
            title: "分身與語錄設定",
            desc: "管理 Enrich 使用者檔案、分身頭像與語錄",
            icon: Sparkles,
            color: "text-fuchsia-400",
          },
          {
            to: `/guilds/${guildId}/logs`,
            title: "紀錄、排程與抽籤池",
            desc: "檢視指令歷史、管理待發排程與抽籤池",
            icon: ScrollText,
            color: "text-amber-400",
          },
        ].map(({ to, title, desc, icon: Icon, color }) => (
          <Link
            key={to}
            to={to}
            className="group flex flex-col justify-between rounded-xl border border-[#3f4147] bg-[#2b2d31] p-4 transition hover:border-[#5865f2] hover:bg-[#313338]"
          >
            <div>
              <Icon className={`h-5 w-5 ${color}`} />
              <h3 className="mt-2.5 text-sm font-semibold text-[#f2f3f5]">
                {title}
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#949ba4]">
                {desc}
              </p>
            </div>
            <span className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-[#5865f2] group-hover:text-indigo-300">
              前往設定
              <ArrowRight className="h-3.5 w-3.5" />
            </span>
          </Link>
        ))}
      </div>

      {/* Quick Module Status Grid */}
      <section className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-[#f2f3f5]">
              模組快速開關
            </h2>
            <p className="mt-0.5 text-xs text-[#949ba4]">
              快速切換各功能模組啟用狀態；如需編輯細部規則，請前往「功能模組管理」。
            </p>
          </div>
          <Link
            to={`/guilds/${guildId}/modules`}
            className="shrink-0 text-xs font-medium text-indigo-300 hover:text-white"
          >
            檢視完整設定 →
          </Link>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {visibleModules.map((mod) => {
            const busy = busyKeys.has(mod.module_key);
            return (
              <div
                key={mod.module_key}
                className="flex items-center justify-between gap-3 rounded-lg border border-[#3f4147]/80 bg-[#232428] px-3.5 py-2.5"
              >
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-[#f2f3f5]">
                    {mod.display_name}
                  </div>
                  <div className="truncate font-mono text-[11px] text-[#949ba4]">
                    {mod.module_key}
                  </div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={mod.enabled}
                  aria-label={`${mod.enabled ? "停用" : "啟用"} ${mod.display_name}`}
                  disabled={busy}
                  onClick={() => void handleQuickToggle(mod)}
                  className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition ${
                    busy ? "cursor-not-allowed opacity-50" : "cursor-pointer"
                  } ${mod.enabled ? "bg-[#23a55a]" : "bg-[#4e5058]"}`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                      mod.enabled ? "translate-x-6" : "translate-x-1"
                    }`}
                  />
                </button>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
