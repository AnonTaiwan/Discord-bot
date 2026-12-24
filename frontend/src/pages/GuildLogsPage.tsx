import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Dices,
  Plus,
  RefreshCw,
  ScrollText,
  Trash2,
  User as UserIcon,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import { ChannelSelect } from "../components/ChannelSelect";
import { ConfirmModal } from "../components/ConfirmModal";
import { useAuth } from "../context/useAuth";
import { useGuild } from "../context/useGuild";
import { useToast } from "../context/useToast";
import type {
  CommandLogDTO,
  DiscordUserDTO,
  LottoPoolResponse,
  ScheduledMessageDTO,
  Snowflake,
} from "../types/api";

function normalizeLottoUsers(res: LottoPoolResponse): DiscordUserDTO[] {
  if (res.users && res.users.length > 0) return res.users;
  return res.user_ids.map((id) => ({
    id,
    username: null,
    display_name: null,
    avatar_url: null,
    in_guild: false,
  }));
}

const PAGE_SIZE = 25;

type ActiveTab = "logs" | "scheduled" | "lotto";

function formatTimestamp(
  iso: string,
  timezone?: string,
  includeSeconds = true,
): string {
  const normalized =
    iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return iso;
  try {
    return new Intl.DateTimeFormat("zh-TW", {
      timeZone: timezone || "Asia/Taipei",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      ...(includeSeconds ? { second: "2-digit" as const } : {}),
      hour12: false,
    }).format(date);
  } catch {
    return date.toLocaleString("zh-TW");
  }
}

export function GuildLogsPage() {
  const { user } = useAuth();
  const { guildId, overview, resources, refreshGuild } = useGuild();
  const toast = useToast();

  const [tab, setTab] = useState<ActiveTab>("logs");
  const [listsError, setListsError] = useState<string | null>(null);

  // Logs state
  const [logs, setLogs] = useState<CommandLogDTO[]>([]);
  const [logsTotal, setLogsTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [loadingLogs, setLoadingLogs] = useState(true);
  const [logsError, setLogsError] = useState<string | null>(null);

  // Scheduled messages state
  const [scheduled, setScheduled] = useState<ScheduledMessageDTO[]>([]);
  const [loadingScheduled, setLoadingScheduled] = useState(true);
  const [cancelTarget, setCancelTarget] = useState<ScheduledMessageDTO | null>(
    null,
  );
  const [canceling, setCanceling] = useState(false);
  const [newSchedChannelId, setNewSchedChannelId] = useState<Snowflake | null>(
    null,
  );
  const [newSchedAt, setNewSchedAt] = useState("");
  const [newSchedMessage, setNewSchedMessage] = useState("");
  const [creatingSchedule, setCreatingSchedule] = useState(false);

  // Lotto pool state
  const [lottoUsers, setLottoUsers] = useState<DiscordUserDTO[]>([]);
  const [loadingLotto, setLoadingLotto] = useState(true);
  const [newLottoUserId, setNewLottoUserId] = useState("");
  const [mutatingLotto, setMutatingLotto] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const listsAbortRef = useRef<AbortController | null>(null);
  const logsAbortRef = useRef<AbortController | null>(null);
  const isMountedRef = useRef(true);
  const sessionGenRef = useRef(0);
  const refreshLockRef = useRef(false);
  const cancelLockRef = useRef(false);
  const createScheduleLockRef = useRef(false);
  const lottoLockRef = useRef(false);

  const channelNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const ch of resources?.text_channels ?? []) {
      map.set(ch.id, `#${ch.name}`);
    }
    return map;
  }, [resources]);

  const fetchLists = useCallback(
    async (controller: AbortController, gen: number) => {
      try {
        const [schedRes, lottoRes] = await Promise.all([
          api.listScheduledMessages(guildId, controller.signal),
          api.getLottoPool(guildId, controller.signal),
        ]);
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setScheduled(schedRes.items);
          setLottoUsers(normalizeLottoUsers(lottoRes));
          setListsError(null);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!isMountedRef.current || sessionGenRef.current !== gen) return;
        const msg =
          err instanceof ApiError ? err.message : "載入資料時發生錯誤。";
        setListsError(msg);
        toast.error(msg);
      } finally {
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setLoadingScheduled(false);
          setLoadingLotto(false);
        }
      }
    },
    [guildId, toast],
  );

  const fetchLogs = useCallback(
    async (pageIndex: number, controller: AbortController, gen: number) => {
      try {
        const res = await api.listCommandLogs(
          guildId,
          PAGE_SIZE,
          pageIndex * PAGE_SIZE,
          controller.signal,
        );
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setLogs(res.items);
          setLogsTotal(res.total);
          setLogsError(null);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!isMountedRef.current || sessionGenRef.current !== gen) return;
        const msg =
          err instanceof ApiError ? err.message : "無法載入指令執行紀錄。";
        setLogsError(msg);
        toast.error(msg);
      } finally {
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setLoadingLogs(false);
        }
      }
    },
    [guildId, toast],
  );

  useEffect(() => {
    isMountedRef.current = true;
    const gen = ++sessionGenRef.current;
    const controller = new AbortController();
    listsAbortRef.current = controller;
    if (guildId) {
      void fetchLists(controller, gen);
    }
    return () => {
      isMountedRef.current = false;
      sessionGenRef.current += 1;
      listsAbortRef.current?.abort();
    };
  }, [guildId, fetchLists]);

  useEffect(() => {
    if (!guildId) return;
    const controller = new AbortController();
    logsAbortRef.current = controller;
    const gen = sessionGenRef.current;
    void fetchLogs(page, controller, gen);
    return () => {
      logsAbortRef.current?.abort();
    };
  }, [guildId, page, fetchLogs]);

  const isLoadingAny =
    refreshing || loadingLogs || loadingScheduled || loadingLotto;

  // Manual refresh preserves user inputs (e.g., newLottoUserId) and active tab/page.
  const handleManualRefresh = async () => {
    if (!guildId || refreshLockRef.current || isLoadingAny) return;
    refreshLockRef.current = true;
    setRefreshing(true);
    listsAbortRef.current?.abort();
    logsAbortRef.current?.abort();
    const gen = sessionGenRef.current;
    const listsController = new AbortController();
    const logsController = new AbortController();
    listsAbortRef.current = listsController;
    logsAbortRef.current = logsController;
    setLoadingScheduled(true);
    setLoadingLotto(true);
    setLoadingLogs(true);
    setListsError(null);
    setLogsError(null);
    try {
      await Promise.all([
        refreshGuild(),
        fetchLists(listsController, gen),
        fetchLogs(page, logsController, gen),
      ]);
    } finally {
      refreshLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setRefreshing(false);
      }
    }
  };

  const handleRetryLists = () => {
    if (!guildId) return;
    listsAbortRef.current?.abort();
    const controller = new AbortController();
    listsAbortRef.current = controller;
    setLoadingScheduled(true);
    setLoadingLotto(true);
    setListsError(null);
    void fetchLists(controller, sessionGenRef.current);
  };

  const handleRetryLogs = () => {
    if (!guildId) return;
    logsAbortRef.current?.abort();
    const controller = new AbortController();
    logsAbortRef.current = controller;
    setLoadingLogs(true);
    setLogsError(null);
    void fetchLogs(page, controller, sessionGenRef.current);
  };

  const handleChangePage = (nextPage: number) => {
    setLoadingLogs(true);
    setLogsError(null);
    setPage(nextPage);
  };

  const handleCreateScheduled = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guildId || !user?.is_developer || createScheduleLockRef.current) return;
    if (!newSchedChannelId) {
      toast.error("請選擇目標文字頻道。");
      return;
    }
    if (!newSchedAt) {
      toast.error("請選擇預計發送時間。");
      return;
    }
    if (!newSchedMessage.trim()) {
      toast.error("請輸入要發送的訊息內容。");
      return;
    }

    const gen = sessionGenRef.current;
    createScheduleLockRef.current = true;
    setCreatingSchedule(true);
    try {
      const created = await api.createScheduledMessage(guildId, {
        channel_id: newSchedChannelId,
        scheduled_at: newSchedAt,
        message: newSchedMessage,
      });
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      setScheduled((prev) =>
        [...prev, created].sort((a, b) =>
          a.scheduled_at.localeCompare(b.scheduled_at),
        ),
      );
      setNewSchedAt("");
      setNewSchedMessage("");
      toast.success("已新增排程訊息。");
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError ? err.message : "新增排程訊息失敗。",
      );
    } finally {
      createScheduleLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setCreatingSchedule(false);
      }
    }
  };

  const handleConfirmCancelScheduled = async () => {
    if (!guildId || !cancelTarget || cancelLockRef.current) return;
    const gen = sessionGenRef.current;
    const targetId = cancelTarget.id;
    cancelLockRef.current = true;
    setCanceling(true);
    try {
      await api.deleteScheduledMessage(guildId, targetId);
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      setScheduled((prev) => prev.filter((item) => item.id !== targetId));
      toast.success("已取消該筆排程訊息。");
      setCancelTarget(null);
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError ? err.message : "取消排程訊息失敗。",
      );
    } finally {
      cancelLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setCanceling(false);
      }
    }
  };

  const handleAddLottoUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guildId || lottoLockRef.current) return;
    const trimmed = newLottoUserId.trim();
    if (!/^[1-9]\d*$/.test(trimmed)) {
      toast.error("請輸入有效的 Discord 使用者 ID（純數字）。");
      return;
    }
    const gen = sessionGenRef.current;
    lottoLockRef.current = true;
    setMutatingLotto(true);
    try {
      const res = await api.addLottoUser(guildId, { user_id: trimmed });
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      setLottoUsers(normalizeLottoUsers(res));
      setNewLottoUserId("");
      toast.success("已將成員加入抽籤池。");
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(err instanceof ApiError ? err.message : "加入抽籤池失敗。");
    } finally {
      lottoLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setMutatingLotto(false);
      }
    }
  };

  const handleRemoveLottoUser = async (userId: Snowflake) => {
    if (!guildId || lottoLockRef.current) return;
    const gen = sessionGenRef.current;
    lottoLockRef.current = true;
    setMutatingLotto(true);
    try {
      const res = await api.removeLottoUser(guildId, userId);
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      setLottoUsers(normalizeLottoUsers(res));
      toast.success("已自抽籤池移除該成員。");
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError ? err.message : "移除抽籤池成員失敗。",
      );
    } finally {
      lottoLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setMutatingLotto(false);
      }
    }
  };

  const totalPages = Math.max(1, Math.ceil(logsTotal / PAGE_SIZE));
  const tz = overview?.core_config.timezone ?? "Asia/Taipei";

  return (
    <>
      <div className="space-y-5">
        {/* Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#3f4147] pb-3">
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["logs", "指令執行紀錄", ScrollText, logsTotal],
                ["scheduled", "待發排程訊息", CalendarClock, scheduled.length],
                ["lotto", "隨機抽籤池", Dices, lottoUsers.length],
              ] as const
            ).map(([key, label, Icon, count]) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition ${
                  tab === key
                    ? "bg-[#5865f2] text-white"
                    : "bg-[#2b2d31] text-[#b5bac1] hover:bg-[#35373c] hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>
                  {label} ({count})
                </span>
              </button>
            ))}
          </div>

          <button
            type="button"
            disabled={isLoadingAny}
            onClick={() => void handleManualRefresh()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#2b2d31] px-3 py-2 text-xs font-medium text-[#dbdee1] ring-1 ring-[#3f4147] hover:bg-[#35373c] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${isLoadingAny ? "animate-spin" : ""}`}
            />
            重新整理
          </button>
        </div>

        {/* Tab 1: Command Logs */}
        {tab === "logs" && (
          <div className="rounded-xl border border-[#3f4147] bg-[#2b2d31]">
            {/* Mobile Card List */}
            <div className="divide-y divide-[#3f4147]/60 md:hidden">
              {loadingLogs ? (
                <div className="px-4 py-8 text-center text-sm text-[#949ba4]">
                  載入紀錄中...
                </div>
              ) : logsError ? (
                <div className="p-4">
                  <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                    <span>{logsError}</span>
                    <button
                      type="button"
                      onClick={handleRetryLogs}
                      className="shrink-0 rounded-lg bg-[#2b2d31] px-3 py-1.5 text-xs font-medium text-[#f2f3f5] ring-1 ring-[#3f4147] hover:bg-[#35373c]"
                    >
                      重試
                    </button>
                  </div>
                </div>
              ) : logs.length === 0 ? (
                <div className="px-4 py-8 text-center text-sm text-[#949ba4]">
                  目前尚無本伺服器的指令執行紀錄。
                </div>
              ) : (
                logs.map((row) => (
                  <div key={row.id} className="space-y-2 p-3.5">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                      <div className="min-w-0">
                        <span className="font-medium text-sm text-[#f2f3f5]">
                          {row.user_name}
                        </span>
                        {row.user_id && (
                          <span className="ml-1.5 font-mono text-[11px] text-[#949ba4]">
                            {row.user_id}
                          </span>
                        )}
                      </div>
                      <span className="shrink-0 font-mono text-[11px] text-[#949ba4]">
                        {formatTimestamp(row.time, tz)}
                      </span>
                    </div>
                    <div className="break-words rounded-md bg-[#1e1f22] px-2.5 py-1.5 font-mono text-xs text-[#dbdee1]">
                      {row.command_content}
                    </div>
                  </div>
                ))
              )}
            </div>

            {/* Desktop Table */}
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[#3f4147] bg-[#232428] text-xs text-[#949ba4]">
                  <tr>
                    <th className="whitespace-nowrap px-4 py-3 font-semibold">
                      時間（{tz}）
                    </th>
                    <th className="whitespace-nowrap px-4 py-3 font-semibold">
                      使用者
                    </th>
                    <th className="min-w-[220px] px-4 py-3 font-semibold">
                      指令內容
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#3f4147]/60">
                  {loadingLogs ? (
                    <tr>
                      <td
                        colSpan={3}
                        className="px-4 py-8 text-center text-sm text-[#949ba4]"
                      >
                        載入紀錄中...
                      </td>
                    </tr>
                  ) : logsError ? (
                    <tr>
                      <td colSpan={3} className="p-4">
                        <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                          <span>{logsError}</span>
                          <button
                            type="button"
                            onClick={handleRetryLogs}
                            className="shrink-0 rounded-lg bg-[#2b2d31] px-3 py-1.5 text-xs font-medium text-[#f2f3f5] ring-1 ring-[#3f4147] hover:bg-[#35373c]"
                          >
                            重試
                          </button>
                        </div>
                      </td>
                    </tr>
                  ) : logs.length === 0 ? (
                    <tr>
                      <td
                        colSpan={3}
                        className="px-4 py-8 text-center text-sm text-[#949ba4]"
                      >
                        目前尚無本伺服器的指令執行紀錄。
                      </td>
                    </tr>
                  ) : (
                    logs.map((row) => (
                      <tr key={row.id} className="hover:bg-[#313338]/70">
                        <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-[#b5bac1]">
                          {formatTimestamp(row.time, tz)}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <div className="font-medium text-[#f2f3f5]">
                            {row.user_name}
                          </div>
                          {row.user_id && (
                            <div className="font-mono text-[11px] text-[#949ba4]">
                              {row.user_id}
                            </div>
                          )}
                        </td>
                        <td className="break-all px-4 py-3 font-mono text-xs text-[#dbdee1]">
                          {row.command_content}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#3f4147] px-4 py-3 text-xs text-[#949ba4]">
              <span>
                第 {page + 1} / {totalPages} 頁（共 {logsTotal} 筆）
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={page <= 0 || loadingLogs}
                  onClick={() => handleChangePage(Math.max(0, page - 1))}
                  className="inline-flex items-center gap-1 rounded-md bg-[#35373c] px-2.5 py-1.5 text-[#f2f3f5] transition hover:bg-[#404249] disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  上一頁
                </button>
                <button
                  type="button"
                  disabled={page + 1 >= totalPages || loadingLogs}
                  onClick={() => handleChangePage(page + 1)}
                  className="inline-flex items-center gap-1 rounded-md bg-[#35373c] px-2.5 py-1.5 text-[#f2f3f5] transition hover:bg-[#404249] disabled:opacity-40"
                >
                  下一頁
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Tab 2: Scheduled Messages */}
        {tab === "scheduled" && (
          <div className="space-y-4">
            {user?.is_developer && (
              <form
                onSubmit={(e) => void handleCreateScheduled(e)}
                className="space-y-3 rounded-xl border border-[#3f4147] bg-[#2b2d31] p-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-[#f2f3f5]">
                    新增排程訊息
                  </h3>
                  <span className="rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300 ring-1 ring-rose-500/30">
                    僅限全域開發者
                  </span>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <ChannelSelect
                    label="目標文字頻道"
                    textChannels={resources?.text_channels ?? []}
                    value={newSchedChannelId}
                    onChange={setNewSchedChannelId}
                  />
                  <div>
                    <label className="mb-1.5 block text-sm font-medium text-[#dbdee1]">
                      預計發送時間（{tz}）
                    </label>
                    <input
                      type="datetime-local"
                      value={newSchedAt}
                      onChange={(e) => setNewSchedAt(e.target.value)}
                      className="w-full rounded-lg border border-[#3f4147] bg-[#1e1f22] px-3 py-2 text-sm text-[#f2f3f5] focus:border-[#5865f2] focus:outline-none"
                    />
                  </div>
                </div>
                <div>
                  <label className="mb-1.5 block text-sm font-medium text-[#dbdee1]">
                    訊息內容
                  </label>
                  <textarea
                    rows={2}
                    maxLength={2000}
                    value={newSchedMessage}
                    onChange={(e) => setNewSchedMessage(e.target.value)}
                    placeholder="輸入預計發送的訊息內容（最多 2000 字元）..."
                    className="w-full rounded-lg border border-[#3f4147] bg-[#1e1f22] px-3 py-2 text-sm text-[#f2f3f5] placeholder-[#949ba4] focus:border-[#5865f2] focus:outline-none"
                  />
                </div>
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={creatingSchedule}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#5865f2] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#4752c4] disabled:opacity-60"
                  >
                    <Plus className="h-4 w-4" />
                    {creatingSchedule ? "排程中..." : "加入排程"}
                  </button>
                </div>
              </form>
            )}

            <div className="space-y-3">
              {loadingScheduled ? (
              <div className="h-32 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]" />
            ) : listsError ? (
              <div className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-5 text-sm text-rose-200">
                <span>{listsError}</span>
                <button
                  type="button"
                  onClick={handleRetryLists}
                  className="shrink-0 rounded-lg bg-[#2b2d31] px-3 py-1.5 text-xs font-medium text-[#f2f3f5] ring-1 ring-[#3f4147] hover:bg-[#35373c]"
                >
                  重試
                </button>
              </div>
            ) : scheduled.length === 0 ? (
              <div className="rounded-xl border border-dashed border-[#3f4147] bg-[#2b2d31]/50 p-10 text-center text-sm text-[#949ba4]">
                目前沒有待發送的排程訊息。
              </div>
            ) : (
              scheduled.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-col justify-between gap-3 rounded-xl border border-[#3f4147] bg-[#2b2d31] p-4 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs text-[#949ba4]">
                      <span className="rounded bg-[#1e1f22] px-2 py-0.5 font-mono text-indigo-300">
                        {channelNameMap.get(item.channel_id) ?? item.channel_id}
                      </span>
                      <span>
                        預計發送：{formatTimestamp(item.scheduled_at, tz, false)}
                      </span>
                    </div>
                    <p className="break-words whitespace-pre-wrap text-sm text-[#f2f3f5]">
                      {item.message}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setCancelTarget(item)}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-200 transition hover:bg-rose-500/20"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    取消排程
                  </button>
                </div>
              ))
            )}
            </div>
          </div>
        )}

        {/* Tab 3: Lotto Pool */}
        {tab === "lotto" && (
          <div className="space-y-4">
            <form
              onSubmit={(e) => void handleAddLottoUser(e)}
              className="flex flex-col gap-2.5 rounded-xl border border-[#3f4147] bg-[#2b2d31] p-4 sm:flex-row"
            >
              <input
                type="text"
                value={newLottoUserId}
                onChange={(e) => setNewLottoUserId(e.target.value)}
                placeholder="輸入要加入抽籤池的 Discord 使用者 ID（純數字）"
                className="flex-1 rounded-lg border border-[#3f4147] bg-[#1e1f22] px-3 py-2 font-mono text-sm text-[#f2f3f5] placeholder-[#949ba4] focus:border-[#5865f2] focus:outline-none"
              />
              <button
                type="submit"
                disabled={mutatingLotto}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#5865f2] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#4752c4] disabled:opacity-60"
              >
                <Plus className="h-4 w-4" />
                加入抽籤池
              </button>
            </form>

            {loadingLotto ? (
              <div className="h-32 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]" />
            ) : listsError ? (
              <div className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-5 text-sm text-rose-200">
                <span>{listsError}</span>
                <button
                  type="button"
                  onClick={handleRetryLists}
                  className="shrink-0 rounded-lg bg-[#2b2d31] px-3 py-1.5 text-xs font-medium text-[#f2f3f5] ring-1 ring-[#3f4147] hover:bg-[#35373c]"
                >
                  重試
                </button>
              </div>
            ) : lottoUsers.length === 0 ? (
              <div className="rounded-xl border border-dashed border-[#3f4147] bg-[#2b2d31]/50 p-10 text-center text-sm text-[#949ba4]">
                本伺服器的隨機抽籤池目前為空。
              </div>
            ) : (
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {lottoUsers.map((member) => {
                  const title =
                    member.display_name || member.username || member.id;
                  const subtitle = member.username
                    ? `@${member.username} · ${member.id}`
                    : member.in_guild
                      ? member.id
                      : `已離開伺服器 · ${member.id}`;
                  return (
                    <div
                      key={member.id}
                      className="flex min-w-0 items-center justify-between gap-2.5 rounded-lg border border-[#3f4147] bg-[#2b2d31] px-3.5 py-2.5"
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        {member.avatar_url ? (
                          <img
                            src={member.avatar_url}
                            alt={title}
                            className="h-8 w-8 shrink-0 rounded-full object-cover"
                          />
                        ) : (
                          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#35373c] text-[#949ba4]">
                            <UserIcon className="h-4 w-4" />
                          </div>
                        )}
                        <div className="min-w-0">
                          <div className="truncate text-sm font-medium text-[#f2f3f5]">
                            {title}
                          </div>
                          <div className="truncate font-mono text-[11px] text-[#949ba4]">
                            {subtitle}
                          </div>
                        </div>
                      </div>
                      <button
                        type="button"
                        disabled={mutatingLotto}
                        onClick={() => void handleRemoveLottoUser(member.id)}
                        className="shrink-0 rounded p-1.5 text-[#949ba4] transition hover:bg-rose-500/15 hover:text-rose-300 disabled:opacity-40"
                        aria-label={`自抽籤池移除 ${title}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      <ConfirmModal
        open={cancelTarget !== null}
        title="取消排程訊息"
        description="確定要取消這筆待發送的排程訊息嗎？取消後將不會再發送至目標頻道。"
        confirmLabel="確認取消"
        danger
        loading={canceling}
        onConfirm={() => void handleConfirmCancelScheduled()}
        onCancel={() => setCancelTarget(null)}
      />
    </>
  );
}
