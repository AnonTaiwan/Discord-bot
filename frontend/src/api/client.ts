import type {
  AdminActionResponse,
  AdminCogsResponse,
  AdminStatusResponse,
  AuthMeResponse,
  BotPublicInfoResponse,
  BulkModuleToggleRequest,
  BulkModuleToggleResponse,
  CommandLogListResponse,
  EnrichProfileCreateRequest,
  EnrichProfileDTO,
  EnrichProfileListResponse,
  EnrichProfileUpdateRequest,
  GuildCoreConfigDTO,
  GuildCoreConfigUpdateRequest,
  GuildListResponse,
  GuildOverviewResponse,
  GuildResourcesResponse,
  LottoAddUserRequest,
  LottoPoolResponse,
  ModuleStatusDTO,
  ModuleUpdateRequest,
  ScheduledMessageCreateRequest,
  ScheduledMessageDTO,
  ScheduledMessageListResponse,
  Snowflake,
} from "../types/api";

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const JSON_CONTENT_TYPE_RE = /\bapplication\/(?:[a-z0-9.+-]+\+)?json\b/i;

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

const PYDANTIC_FIELD_LABELS: Record<string, string> = {
  // Core guild settings & module request wrappers
  timezone: "時區",
  bot_playground_channel_id: "機器人遊樂場頻道",
  admin_channel_id: "管理員通知頻道",
  channel_log_channel_id: "頻道訊息備份頻道",
  worker_channel_id: "工作人員頻道",
  offtopic_channel_id: "閒聊頻道",
  test_channel_id: "測試／除錯頻道",
  tts_channel_id: "語音 TTS 頻道",
  operator_role_ids: "操作者身分組",
  worker_role_ids: "工作人員身分組",
  enabled: "啟用狀態",
  module_keys: "模組清單",
  // Common & channel/role fields
  id: "識別碼",
  name: "名稱",
  channel_id: "頻道",
  allowed_channel_ids: "允許的頻道",
  ignored_channel_ids: "忽略的頻道",
  allowed_role_ids: "授權身分組",
  restrict_to_playground: "限制於遊樂場頻道",
  // Say & trace link warning
  quick_messages: "常用快捷訊息",
  warn_instagram: "警告 Instagram 連結",
  warn_facebook: "警告 Facebook 連結",
  fix_tweet_bot_id: "FixTweet 機器人 ID",
  // Health & routine tasks
  endpoints: "檢查網址",
  schedule_hours: "排程小時",
  countdowns: "倒數項目",
  target_date: "目標日期",
  template: "顯示範本",
  greeting_enabled: "每日早安問候",
  greeting_channel_id: "早安問候頻道",
  greeting_hour: "早安問候時間",
  custom_routines: "自訂排程",
  event_days: "活動天數",
  hours: "執行小時",
  message: "訊息內容",
  scheduled_at: "預計發送時間",
  mention_user_ids: "提及成員 ID",
  kind: "任務類型",
  // Interactive (fun_punish, gacha, lotto, omikuji, commend)
  rate_limit_count: "頻率限制次數",
  rate_limit_window_sec: "頻率限制時間窗",
  emoji_n: "N 稀有度表情符號",
  emoji_r: "R 稀有度表情符號",
  emoji_sr: "SR 稀有度表情符號",
  normal_rates: "一般池機率",
  fes_rates: "Fes 池機率",
  admin_only_manage: "僅限管理員管理",
  rate_limit_sec: "抽籤冷卻時間",
  daily_reset_channel_id: "每日重設公告頻道",
  daikyo_commend_enabled: "大凶連動表揚紀錄",
  special_events: "特殊日期事件",
  month: "月份",
  day: "日期",
  forced_result: "指定運勢",
  pic_filename: "圖片檔名",
  user_ids: "指定使用者 ID",
  timeout_threshold: "禁言門檻次數",
  timeout_seconds: "禁言秒數",
  enable_auto_timeout: "自動禁言開關",
  // Admin / log / member
  cooldown_minutes: "冷卻時間（分鐘）",
  log_channel_id: "管理紀錄頻道",
  record_command_logs: "記錄指令執行紀錄",
  auto_detect: "自動偵測開關",
  required_role_id: "應持有身分組",
  missing_role_id: "缺漏時補發身分組",
  notify_role_id: "通知身分組",
  bot_role_id: "機器人身分組",
  // Auto reply
  replies: "自動回覆規則",
  tagged_replies: "標記回覆規則",
  sticker_replies: "貼圖回覆規則",
  special_care: "特別關注規則",
  webhook_replies: "Webhook 回覆規則",
  reply: "回覆內容",
  triggers: "觸發關鍵字",
  probability: "觸發機率",
  sticker_id: "貼圖 ID",
  user_id: "使用者 ID",
  is_media: "靜態圖片回覆",
  webhook_user_id: "Webhook 使用者 ID",
  ignore_user_ids: "忽略的發言者 ID",
  // Enrich & record
  online_remind_channel_id: "上線提醒頻道",
  trigger_probability: "隨機觸發機率",
  online_remind_probability: "上線提醒機率",
  gender: "稱謂／性別標記",
  status: "啟用分身語錄",
  online_remind: "上線提醒",
  personas: "分身清單",
  custom_messages: "自訂語錄",
  avatar_b64: "頭像圖片",
  output_channel_id: "錄音輸出頻道",
  drive_upload_enabled: "Google Drive 上傳",
  google_drive_folder_id: "Google Drive 資料夾 ID",
  auto_restart_minutes: "自動重啟錄音間隔",
};

function formatErrorLocation(rawLoc: unknown[]): string {
  const parts: string[] = [];
  for (const seg of rawLoc) {
    if (seg === "body" || seg === "config") continue;
    if (typeof seg === "number" || /^\d+$/.test(String(seg))) {
      parts.push(`第 ${Number(seg) + 1} 項`);
    } else {
      const key = String(seg);
      parts.push(PYDANTIC_FIELD_LABELS[key] ?? key);
    }
  }
  return parts.join(" > ");
}

function localizePydanticMessage(rawMsg: string): string {
  const cleaned = rawMsg.replace(/^(?:Value error|Assertion failed),\s*/i, "").trim();

  if (/^Field required$/i.test(cleaned)) {
    return "此為必填欄位";
  }
  if (/^Extra inputs are not permitted$/i.test(cleaned)) {
    return "包含不支援的多餘欄位";
  }
  if (/^Input should be a valid string/i.test(cleaned)) {
    return "請輸入有效的文字";
  }
  if (/^Input should be a valid integer/i.test(cleaned)) {
    return "請輸入有效的整數";
  }
  if (/^Input should be a valid number/i.test(cleaned)) {
    return "請輸入有效的數值";
  }
  if (/^Input should be a valid boolean/i.test(cleaned)) {
    return "請選擇有效的布林值";
  }
  if (/^Input should be a valid list/i.test(cleaned)) {
    return "格式必須為清單";
  }
  if (/^Input should be a valid dictionary/i.test(cleaned)) {
    return "格式必須為物件";
  }
  if (/^Input should be a valid URL/i.test(cleaned)) {
    return "請輸入有效的網址";
  }

  let match = cleaned.match(/^String should have at least (\d+) characters?$/i);
  if (match) {
    return match[1] === "1" ? "此欄位不可為空" : `至少需輸入 ${match[1]} 個字元`;
  }

  match = cleaned.match(/^String should have at most (\d+) characters?$/i);
  if (match) {
    return `最多不可超過 ${match[1]} 個字元`;
  }

  if (/^String should match pattern/i.test(cleaned)) {
    return "輸入格式不正確";
  }

  match = cleaned.match(/^List should have at least (\d+) items?/i);
  if (match) {
    return `至少需包含 ${match[1]} 個項目`;
  }

  match = cleaned.match(/^List should have at most (\d+) items?/i);
  if (match) {
    return `最多不可超過 ${match[1]} 個項目`;
  }

  match = cleaned.match(/^Input should be greater than or equal to ([^\s]+)$/i);
  if (match) {
    return `數值不可小於 ${match[1]}`;
  }

  match = cleaned.match(/^Input should be less than or equal to ([^\s]+)$/i);
  if (match) {
    return `數值不可大於 ${match[1]}`;
  }

  match = cleaned.match(/^Input should be greater than ([^\s]+)$/i);
  if (match) {
    return `數值必須大於 ${match[1]}`;
  }

  match = cleaned.match(/^Input should be less than ([^\s]+)$/i);
  if (match) {
    return `數值必須小於 ${match[1]}`;
  }

  if (/^Input should be /i.test(cleaned)) {
    return "選項值不在允許範圍內";
  }

  return cleaned;
}

function formatErrorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const messages = detail
        .map((item) => {
          if (typeof item === "string") return localizePydanticMessage(item);
          if (item && typeof item === "object") {
            const msg = "msg" in item ? String((item as { msg: unknown }).msg) : "";
            const loc =
              "loc" in item && Array.isArray((item as { loc: unknown }).loc)
                ? formatErrorLocation((item as { loc: unknown[] }).loc)
                : "";
            const localized = localizePydanticMessage(msg);
            return loc ? `${loc}：${localized}` : localized;
          }
          return "";
        })
        .filter(Boolean);
      if (messages.length > 0) {
        return messages.join("；");
      }
    }
  }

  switch (status) {
    case 400:
      return "請求參數格式不正確，請檢查輸入內容後重試。";
    case 401:
      return "登入工作階段已失效，請重新使用 Discord 登入。";
    case 403:
      return "您沒有權限執行此操作。";
    case 404:
      return "找不到指定的伺服器或資源，請確認機器人仍在該伺服器中。";
    case 409:
      return "資料發生衝突，請重新整理頁面後再試。";
    case 422:
      return "設定驗證失敗，請檢查欄位格式與數值範圍。";
    case 429:
      return "操作過於頻繁，請稍候片刻再試。";
    default:
      return status >= 500
        ? "伺服器發生未預期錯誤，請稍後再試。"
        : `請求失敗（HTTP ${status}）。`;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  /** Set true on `/api/auth/me` so initial auth probe doesn't force a redirect loop. */
  skipAuthRedirect?: boolean;
}

async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {
    Accept: "application/json",
  };

  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  if (MUTATING_METHODS.has(method)) {
    const csrfToken = getCookie("csrf_token");
    if (csrfToken) {
      headers["X-CSRF-Token"] = csrfToken;
    }
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "include",
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError(0, "無法連線至伺服器，請檢查網路連線後重試。");
  }

  if (response.status === 401) {
    if (!options.skipAuthRedirect && typeof window !== "undefined") {
      const currentPath = window.location.pathname + window.location.search;
      if (!window.location.pathname.startsWith("/login")) {
        const nextParam =
          currentPath && currentPath.startsWith("/") && !currentPath.startsWith("//")
            ? `?next=${encodeURIComponent(currentPath)}`
            : "";
        window.location.assign(`/login${nextParam}`);
      }
    }
    throw new ApiError(401, formatErrorMessage(401, null));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  const isJson = JSON_CONTENT_TYPE_RE.test(contentType);
  let parsedBody: unknown = null;
  let parseFailed = false;

  if (isJson) {
    try {
      parsedBody = await response.json();
    } catch {
      parsedBody = null;
      parseFailed = true;
    }
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      formatErrorMessage(response.status, parsedBody),
      parsedBody,
    );
  }

  if (
    !isJson ||
    parseFailed ||
    parsedBody === null ||
    typeof parsedBody !== "object" ||
    Array.isArray(parsedBody)
  ) {
    throw new ApiError(
      response.status,
      "伺服器回傳非預期的回應格式，請稍後再試。",
    );
  }

  return parsedBody as T;
}

// ---------------------------------------------------------------------------
// Typed Endpoint Helpers
// ---------------------------------------------------------------------------

export const api = {
  // Public bot info
  getBotInfo(signal?: AbortSignal): Promise<BotPublicInfoResponse> {
    return apiRequest<BotPublicInfoResponse>("/api/healthz", {
      signal,
      skipAuthRedirect: true,
    });
  },

  // Auth
  getMe(signal?: AbortSignal): Promise<AuthMeResponse> {
    return apiRequest<AuthMeResponse>("/api/auth/me", {
      signal,
      skipAuthRedirect: true,
    });
  },

  logout(): Promise<void> {
    return apiRequest<void>("/api/auth/logout", {
      method: "POST",
      skipAuthRedirect: true,
    });
  },

  // Guilds
  listGuilds(refresh = false, signal?: AbortSignal): Promise<GuildListResponse> {
    const query = refresh ? "?refresh=1" : "";
    return apiRequest<GuildListResponse>(`/api/guilds${query}`, { signal });
  },

  getGuildOverview(
    guildId: Snowflake,
    signal?: AbortSignal,
  ): Promise<GuildOverviewResponse> {
    return apiRequest<GuildOverviewResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/overview`,
      { signal },
    );
  },

  getGuildResources(
    guildId: Snowflake,
    signal?: AbortSignal,
  ): Promise<GuildResourcesResponse> {
    return apiRequest<GuildResourcesResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/resources`,
      { signal },
    );
  },

  updateCoreConfig(
    guildId: Snowflake,
    payload: GuildCoreConfigUpdateRequest,
  ): Promise<GuildCoreConfigDTO> {
    return apiRequest<GuildCoreConfigDTO>(
      `/api/guilds/${encodeURIComponent(guildId)}/core`,
      { method: "PUT", body: payload },
    );
  },

  updateGuildModule(
    guildId: Snowflake,
    moduleKey: string,
    payload: ModuleUpdateRequest,
  ): Promise<ModuleStatusDTO> {
    return apiRequest<ModuleStatusDTO>(
      `/api/guilds/${encodeURIComponent(guildId)}/modules/${encodeURIComponent(moduleKey)}`,
      { method: "PUT", body: payload },
    );
  },

  bulkToggleGuildModules(
    guildId: Snowflake,
    payload: BulkModuleToggleRequest,
  ): Promise<BulkModuleToggleResponse> {
    return apiRequest<BulkModuleToggleResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/modules/bulk`,
      { method: "POST", body: payload },
    );
  },

  // Enrich
  listEnrichProfiles(
    guildId: Snowflake,
    signal?: AbortSignal,
  ): Promise<EnrichProfileListResponse> {
    return apiRequest<EnrichProfileListResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/enrich/profiles`,
      { signal },
    );
  },

  createEnrichProfile(
    guildId: Snowflake,
    payload: EnrichProfileCreateRequest,
  ): Promise<EnrichProfileDTO> {
    return apiRequest<EnrichProfileDTO>(
      `/api/guilds/${encodeURIComponent(guildId)}/enrich/profiles`,
      { method: "POST", body: payload },
    );
  },

  updateEnrichProfile(
    guildId: Snowflake,
    profileId: number,
    payload: EnrichProfileUpdateRequest,
  ): Promise<EnrichProfileDTO> {
    return apiRequest<EnrichProfileDTO>(
      `/api/guilds/${encodeURIComponent(guildId)}/enrich/profiles/${profileId}`,
      { method: "PUT", body: payload },
    );
  },

  deleteEnrichProfile(guildId: Snowflake, profileId: number): Promise<void> {
    return apiRequest<void>(
      `/api/guilds/${encodeURIComponent(guildId)}/enrich/profiles/${profileId}`,
      { method: "DELETE" },
    );
  },

  // Lotto
  getLottoPool(
    guildId: Snowflake,
    signal?: AbortSignal,
  ): Promise<LottoPoolResponse> {
    return apiRequest<LottoPoolResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/lotto`,
      { signal },
    );
  },

  addLottoUser(
    guildId: Snowflake,
    payload: LottoAddUserRequest,
  ): Promise<LottoPoolResponse> {
    return apiRequest<LottoPoolResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/lotto`,
      { method: "POST", body: payload },
    );
  },

  removeLottoUser(
    guildId: Snowflake,
    userId: Snowflake,
  ): Promise<LottoPoolResponse> {
    return apiRequest<LottoPoolResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/lotto/${encodeURIComponent(userId)}`,
      { method: "DELETE" },
    );
  },

  // Scheduled messages
  listScheduledMessages(
    guildId: Snowflake,
    signal?: AbortSignal,
  ): Promise<ScheduledMessageListResponse> {
    return apiRequest<ScheduledMessageListResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/scheduled-messages`,
      { signal },
    );
  },

  createScheduledMessage(
    guildId: Snowflake,
    payload: ScheduledMessageCreateRequest,
  ): Promise<ScheduledMessageDTO> {
    return apiRequest<ScheduledMessageDTO>(
      `/api/guilds/${encodeURIComponent(guildId)}/scheduled-messages`,
      { method: "POST", body: payload },
    );
  },

  deleteScheduledMessage(guildId: Snowflake, id: number): Promise<void> {
    return apiRequest<void>(
      `/api/guilds/${encodeURIComponent(guildId)}/scheduled-messages/${id}`,
      { method: "DELETE" },
    );
  },

  // Command logs
  listCommandLogs(
    guildId: Snowflake,
    limit: number,
    offset: number,
    signal?: AbortSignal,
  ): Promise<CommandLogListResponse> {
    return apiRequest<CommandLogListResponse>(
      `/api/guilds/${encodeURIComponent(guildId)}/logs?limit=${limit}&offset=${offset}`,
      { signal },
    );
  },

  // Developer Admin
  getAdminStatus(signal?: AbortSignal): Promise<AdminStatusResponse> {
    return apiRequest<AdminStatusResponse>("/api/admin/status", { signal });
  },

  listAdminCogs(signal?: AbortSignal): Promise<AdminCogsResponse> {
    return apiRequest<AdminCogsResponse>("/api/admin/cogs", { signal });
  },

  reloadCog(cogName: string): Promise<AdminActionResponse> {
    return apiRequest<AdminActionResponse>(
      `/api/admin/cogs/${encodeURIComponent(cogName)}/reload`,
      { method: "POST" },
    );
  },

  clearCaches(): Promise<AdminActionResponse> {
    return apiRequest<AdminActionResponse>("/api/admin/cache/clear", {
      method: "POST",
    });
  },

  restartBot(): Promise<AdminActionResponse> {
    return apiRequest<AdminActionResponse>("/api/admin/restart", {
      method: "POST",
    });
  },
};
