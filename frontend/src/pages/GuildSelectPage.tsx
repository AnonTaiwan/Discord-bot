import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Blocks,
  ExternalLink,
  PlusCircle,
  RefreshCw,
  Server,
  ShieldAlert,
  Users,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import { Layout } from "../components/Layout";
import { useAuth } from "../context/useAuth";
import { useToast } from "../context/useToast";
import type { GuildSummary } from "../types/api";

const DISCORD_INVITE_URL_RE =
  /^https:\/\/discord\.com\/oauth2\/authorize(?:[/?#]|$)/;

function buildInviteUrl(
  baseInviteUrl: string | null,
  guildId: string,
): string | null {
  if (!baseInviteUrl) return null;
  const trimmed = baseInviteUrl.trim();
  if (!DISCORD_INVITE_URL_RE.test(trimmed)) return null;
  const separator = trimmed.includes("?") ? "&" : "?";
  return `${trimmed}${separator}guild_id=${encodeURIComponent(guildId)}&disable_guild_select=true`;
}

export function GuildSelectPage() {
  const { user } = useAuth();
  const toast = useToast();
  const [guilds, setGuilds] = useState<GuildSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const refreshLockRef = useRef(false);
  const isMountedRef = useRef(true);

  const fetchGuilds = useCallback(
    async (forceRefresh: boolean, controller: AbortController) => {
      try {
        const res = await api.listGuilds(forceRefresh, controller.signal);
        if (!controller.signal.aborted && isMountedRef.current) {
          setGuilds(res.guilds);
          setErrorMsg(null);
          if (forceRefresh) {
            toast.success("已重新整理伺服器清單。");
          }
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!isMountedRef.current) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "無法載入伺服器清單，請稍後再試。";
        setErrorMsg(msg);
        toast.error(msg);
      } finally {
        if (!controller.signal.aborted && isMountedRef.current) {
          setLoading(false);
          setRefreshing(false);
        }
        refreshLockRef.current = false;
      }
    },
    [toast],
  );

  useEffect(() => {
    isMountedRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;
    api
      .listGuilds(false, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted && isMountedRef.current) {
          setGuilds(res.guilds);
          setErrorMsg(null);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!isMountedRef.current || controller.signal.aborted) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "無法載入伺服器清單，請稍後再試。";
        setErrorMsg(msg);
        toast.error(msg);
        setLoading(false);
      });
    return () => {
      isMountedRef.current = false;
      abortRef.current?.abort();
    };
  }, [toast]);

  const handleRefresh = () => {
    if (refreshLockRef.current || !isMountedRef.current) return;
    refreshLockRef.current = true;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setRefreshing(true);
    setErrorMsg(null);
    void fetchGuilds(true, controller);
  };

  const joinedGuilds = useMemo(
    () => guilds.filter((g) => g.bot_present),
    [guilds],
  );
  const inviteGuilds = useMemo(
    () => guilds.filter((g) => !g.bot_present),
    [guilds],
  );

  return (
    <Layout pageTitle="選擇要管理的伺服器">
      <div className="space-y-8">
        {/* Header Bar */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold text-[#f2f3f5]">您的可管理伺服器</h2>
            <p className="mt-1 text-sm text-[#949ba4]">
              僅顯示您擁有「管理伺服器」或「管理員」權限的 Discord 伺服器。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            {user?.is_developer && (
              <Link
                to="/admin"
                className="inline-flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-sm font-medium text-rose-200 transition hover:bg-rose-500/25"
              >
                <ShieldAlert className="h-4 w-4" />
                開發者控制面板
              </Link>
            )}
            <button
              type="button"
              disabled={refreshing || loading}
              onClick={handleRefresh}
              className="inline-flex items-center gap-2 rounded-lg bg-[#2b2d31] px-3.5 py-2 text-sm font-medium text-[#f2f3f5] ring-1 ring-[#3f4147] transition hover:bg-[#35373c] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <RefreshCw
                className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`}
              />
              重新整理清單
            </button>
          </div>
        </div>

        {errorMsg && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {errorMsg}
          </div>
        )}

        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, idx) => (
              <div
                key={idx}
                className="h-36 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]"
              />
            ))}
          </div>
        ) : (
          <>
            {/* Joined Guilds */}
            <section>
              <div className="mb-3 flex items-center gap-2">
                <Server className="h-4 w-4 text-emerald-400" />
                <h3 className="text-base font-semibold text-[#f2f3f5]">
                  已加入機器人的伺服器 ({joinedGuilds.length})
                </h3>
              </div>

              {joinedGuilds.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[#3f4147] bg-[#2b2d31]/50 p-8 text-center text-sm text-[#949ba4]">
                  目前沒有已加入機器人的可管理伺服器，請從下方清單邀請機器人加入您的伺服器。
                </div>
              ) : (
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {joinedGuilds.map((guild) => (
                    <Link
                      key={guild.guild_id}
                      to={`/guilds/${guild.guild_id}`}
                      className="group flex flex-col justify-between rounded-xl border border-[#3f4147] bg-[#2b2d31] p-4 transition hover:border-[#5865f2] hover:bg-[#313338]"
                    >
                      <div className="flex items-center gap-3.5">
                        {guild.icon_url ? (
                          <img
                            src={guild.icon_url}
                            alt={guild.name}
                            className="h-12 w-12 shrink-0 rounded-full object-cover ring-2 ring-[#3f4147] group-hover:ring-[#5865f2]"
                          />
                        ) : (
                          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[#35373c] text-base font-bold text-[#dbdee1]">
                            {guild.name.slice(0, 2)}
                          </div>
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <h4 className="truncate text-sm font-semibold text-[#f2f3f5]">
                              {guild.name}
                            </h4>
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[#949ba4]">
                            {guild.member_count !== null && (
                              <span className="inline-flex items-center gap-1">
                                <Users className="h-3.5 w-3.5" />
                                {guild.member_count.toLocaleString()} 位成員
                              </span>
                            )}
                            <span className="inline-flex items-center gap-1 text-emerald-400">
                              <Blocks className="h-3.5 w-3.5" />
                              已啟用 {guild.enabled_module_count} 個模組
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="mt-4 flex items-center justify-between border-t border-[#3f4147]/70 pt-3">
                        {guild.is_developer_view ? (
                          <span className="rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300 ring-1 ring-rose-500/30">
                            開發者全域視角
                          </span>
                        ) : (
                          <span className="text-xs text-[#949ba4]">
                            點選進入管理
                          </span>
                        )}
                        <span className="rounded-lg bg-[#5865f2] px-3 py-1 text-xs font-medium text-white transition group-hover:bg-[#4752c4]">
                          管理設定
                        </span>
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </section>

            {/* Not Yet Joined Guilds */}
            <section>
              <div className="mb-3 flex items-center gap-2">
                <PlusCircle className="h-4 w-4 text-[#949ba4]" />
                <h3 className="text-base font-semibold text-[#f2f3f5]">
                  尚未加入機器人的伺服器 ({inviteGuilds.length})
                </h3>
              </div>

              {inviteGuilds.length === 0 ? (
                <div className="rounded-xl border border-[#3f4147]/60 bg-[#2b2d31]/40 p-6 text-center text-sm text-[#949ba4]">
                  您所有可管理的伺服器皆已加入機器人。
                </div>
              ) : (
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {inviteGuilds.map((guild) => {
                    const inviteHref = buildInviteUrl(
                      user?.invite_url ?? null,
                      guild.guild_id,
                    );
                    return (
                      <div
                        key={guild.guild_id}
                        className="flex items-center justify-between gap-3 rounded-xl border border-[#3f4147]/80 bg-[#2b2d31]/60 p-4"
                      >
                        <div className="flex min-w-0 items-center gap-3">
                          {guild.icon_url ? (
                            <img
                              src={guild.icon_url}
                              alt={guild.name}
                              className="h-11 w-11 shrink-0 rounded-full object-cover opacity-80"
                            />
                          ) : (
                            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#35373c] text-sm font-bold text-[#949ba4]">
                              {guild.name.slice(0, 2)}
                            </div>
                          )}
                          <div className="min-w-0">
                            <div className="truncate text-sm font-semibold text-[#dbdee1]">
                              {guild.name}
                            </div>
                            <div className="text-xs text-[#949ba4]">
                              尚未加入機器人
                            </div>
                          </div>
                        </div>

                        {inviteHref ? (
                          <a
                            href={inviteHref}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-[#35373c] px-3 py-1.5 text-xs font-medium text-[#f2f3f5] transition hover:bg-[#5865f2] hover:text-white"
                          >
                            邀請加入
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        ) : (
                          <span className="text-xs text-[#949ba4]">
                            未設定邀請連結
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </Layout>
  );
}
