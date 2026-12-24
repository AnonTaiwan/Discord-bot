import {
  MAX_AUTO_REPLY_TRIGGERS,
  MAX_AUTO_REPLY_TRIGGER_LEN,
  type AutoReplyRule,
  type AutoReplySpecialCareRule,
  type AutoReplyStickerRule,
  type AutoReplyWebhookRule,
  type CountdownItem,
  type CustomRoutineItem,
  type GuildResourcesResponse,
  type ModuleConfig,
  type ModuleKey,
  type OmikujiSpecialEvent,
  type Snowflake,
} from "../../types/api";

const SNOWFLAKE_RE = /^[1-9]\d*$/;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export function isValidSnowflake(val: string | null | undefined): boolean {
  return typeof val === "string" && SNOWFLAKE_RE.test(val.trim());
}

export function isValidPublicHttpUrlSyntax(val: string): boolean {
  const trimmed = val.trim();
  if (!trimmed) return false;
  try {
    const parsed = new URL(trimmed);
    return (
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      Boolean(parsed.hostname)
    );
  } catch {
    return false;
  }
}

let fallbackKeyCounter = 1;

export function createItemKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `key_${Date.now().toString(36)}_${fallbackKeyCounter++}`;
}

export type Keyed<T> = T & { _key: string };

const KEYED_OBJECT_ARRAY_FIELDS = new Set([
  "countdowns",
  "custom_routines",
  "special_events",
  "replies",
  "tagged_replies",
  "sticker_replies",
  "special_care",
  "webhook_replies",
]);

/**
 * Attach stable client-only `_key` UUIDs to object list items in a module config draft.
 */
export function hydrateConfigKeys(
  rawConfig: Record<string, unknown>,
): Record<string, unknown> {
  const cloned = structuredClone(rawConfig);
  for (const field of KEYED_OBJECT_ARRAY_FIELDS) {
    const val = cloned[field];
    if (Array.isArray(val)) {
      cloned[field] = val.map((item) => {
        if (item && typeof item === "object" && !Array.isArray(item)) {
          const rec = item as Record<string, unknown>;
          return {
            ...rec,
            _key:
              typeof rec._key === "string" && rec._key
                ? rec._key
                : createItemKey(),
          };
        }
        return item;
      });
    }
  }
  return cloned;
}

/**
 * Strip client-only `_key` UUIDs from a module config draft before dirty-checking or saving.
 */
export function stripConfigKeys(
  draftConfig: Record<string, unknown>,
): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  for (const [key, val] of Object.entries(draftConfig)) {
    if (KEYED_OBJECT_ARRAY_FIELDS.has(key) && Array.isArray(val)) {
      result[key] = val.map((item) => {
        if (item && typeof item === "object" && !Array.isArray(item)) {
          const copy = { ...(item as Record<string, unknown>) };
          delete copy._key;
          return copy;
        }
        return item;
      });
    } else {
      result[key] = val;
    }
  }
  return result;
}

export function asKeyedList<T extends object>(val: unknown): Keyed<T>[] {
  if (!Array.isArray(val)) return [];
  return val as Keyed<T>[];
}

export interface ModuleConfigFormProps {
  guildId: Snowflake;
  moduleKey: ModuleKey;
  config: Record<string, unknown>;
  resources: GuildResourcesResponse;
  isDeveloper: boolean;
  onChange: (nextConfig: Record<string, unknown>) => void;
}

export function makeFieldSetter<T extends ModuleConfig>(
  config: Record<string, unknown>,
  onChange: (nextConfig: Record<string, unknown>) => void,
) {
  return <K extends keyof T & string>(key: K, value: T[K]) => {
    onChange({ ...config, [key]: value });
  };
}

export const INPUT_CLASS =
  "w-full rounded-lg border border-[#3f4147] bg-[#1e1f22] px-3 py-2 text-sm text-[#f2f3f5] placeholder-[#949ba4] focus:border-[#5865f2] focus:outline-none focus:ring-2 focus:ring-[#5865f2]/30 disabled:cursor-not-allowed disabled:opacity-50";

export const LABEL_CLASS = "mb-1.5 block text-sm font-medium text-[#dbdee1]";

export function asBool(val: unknown, fallback = false): boolean {
  return typeof val === "boolean" ? val : fallback;
}

export function asNum(val: unknown, fallback: number): number {
  return typeof val === "number" && Number.isFinite(val) ? val : fallback;
}

export function asStr(val: unknown, fallback = ""): string {
  return typeof val === "string" ? val : fallback;
}

export function asSnowflake(val: unknown): Snowflake | null {
  if (val === null || val === undefined || val === "") return null;
  return String(val);
}

export function asSnowflakeList(val: unknown): Snowflake[] {
  if (!Array.isArray(val)) return [];
  return val.map((v) => String(v)).filter(Boolean);
}

export function asStringList(val: unknown): string[] {
  if (!Array.isArray(val)) return [];
  return val.map((v) => String(v));
}

export function asNumberList(val: unknown, fallback: number[] = []): number[] {
  if (!Array.isArray(val)) return fallback;
  return val.map((v) => Number(v)).filter((n) => Number.isFinite(n));
}

function isInvalidProbability(val: number | undefined): boolean {
  return val === undefined || !Number.isFinite(val) || val < 0 || val > 1;
}

function validateTriggers(triggers: string[] | undefined, label: string): string | null {
  const list = triggers ?? [];
  if (list.length === 0) {
    return `${label}：請至少輸入一個觸發關鍵字。`;
  }
  if (list.length > MAX_AUTO_REPLY_TRIGGERS) {
    return `${label}：觸發關鍵字上限為 ${MAX_AUTO_REPLY_TRIGGERS} 個。`;
  }
  if (list.some((t) => t.length > MAX_AUTO_REPLY_TRIGGER_LEN)) {
    return `${label}：單一觸發關鍵字不可超過 ${MAX_AUTO_REPLY_TRIGGER_LEN} 字元。`;
  }
  return null;
}

/**
 * Pure structural validator executed before saving a module config draft.
 * Returns a localized error message if invalid, or `null` if valid.
 */
export function validateModuleConfig(
  moduleKey: ModuleKey,
  config: Record<string, unknown>,
): string | null {
  switch (moduleKey) {
    case "trace_link_warning": {
      const botId = asSnowflake(config.fix_tweet_bot_id);
      if (botId && !isValidSnowflake(botId)) {
        return "FixTweet 機器人使用者 ID 格式不正確（須為正整數）。";
      }
      return null;
    }

    case "health": {
      const endpoints = asStringList(config.endpoints);
      for (let i = 0; i < endpoints.length; i++) {
        if (!isValidPublicHttpUrlSyntax(endpoints[i])) {
          return `檢查端點 #${i + 1}：請輸入有效的公開 http:// 或 https:// 網址。`;
        }
      }
      return null;
    }

    case "routine_manage": {
      const items = Array.isArray(config.countdowns)
        ? (config.countdowns as CountdownItem[])
        : [];
      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        if (!isValidSnowflake(item.channel_id)) {
          return `倒數頻道 #${i + 1}：請選擇目標頻道。`;
        }
        if (!DATE_RE.test(item.target_date ?? "")) {
          return `倒數頻道 #${i + 1}：請選擇有效的目標日期（YYYY-MM-DD）。`;
        }
        if (!(item.template ?? "").trim()) {
          return `倒數頻道 #${i + 1}：請輸入頻道名稱模板。`;
        }
      }
      return null;
    }

    case "routine_message": {
      const greetingHour = asNum(config.greeting_hour, 9);
      if (!Number.isInteger(greetingHour) || greetingHour < 0 || greetingHour > 23) {
        return "早安問候時間須為 0 至 23 之間的整數。";
      }
      const routines = Array.isArray(config.custom_routines)
        ? (config.custom_routines as CustomRoutineItem[])
        : [];
      for (let i = 0; i < routines.length; i++) {
        const item = routines[i];
        if (!(item.name ?? "").trim()) {
          return `提醒任務 #${i + 1}：請輸入任務名稱。`;
        }
        if (item.kind !== "daily" && !DATE_RE.test(item.target_date ?? "")) {
          return `提醒任務 #${i + 1}：此類型須填寫有效的目標日期（YYYY-MM-DD）。`;
        }
        if (
          item.kind === "daily" &&
          item.target_date &&
          !DATE_RE.test(item.target_date)
        ) {
          return `提醒任務 #${i + 1}：目標日期格式須為 YYYY-MM-DD。`;
        }
        if (!isValidSnowflake(item.channel_id)) {
          return `提醒任務 #${i + 1}：請選擇發送頻道。`;
        }
        if ((item.hours ?? []).length === 0) {
          return `提醒任務 #${i + 1}：請至少選取 1 個執行小時。`;
        }
        if (!(item.message ?? "").trim()) {
          return `提醒任務 #${i + 1}：請輸入發送訊息內容。`;
        }
      }
      return null;
    }

    case "gacha": {
      if (!asStr(config.emoji_n, "🟦").trim()) {
        return "N 稀有度表情符號不可為空。";
      }
      if (!asStr(config.emoji_r, "🟨").trim()) {
        return "R 稀有度表情符號不可為空。";
      }
      if (!asStr(config.emoji_sr, "🟪").trim()) {
        return "SR 稀有度表情符號不可為空。";
      }
      const validateRates = (arr: number[], label: string): string | null => {
        if (arr.length !== 3) {
          return `${label}須包含 N / R / SR 三個權重數值。`;
        }
        if (arr.some((v) => !Number.isInteger(v) || v < 0)) {
          return `${label}各項權重須為大於等於 0 的整數。`;
        }
        if (arr[0] + arr[1] + arr[2] <= 0) {
          return `${label}三項權重總和須大於 0。`;
        }
        return null;
      };
      const normalErr = validateRates(
        asNumberList(config.normal_rates, [785, 185, 30]),
        "普通池權重",
      );
      if (normalErr) return normalErr;
      const fesErr = validateRates(
        asNumberList(config.fes_rates, [755, 185, 60]),
        "FES 池權重",
      );
      if (fesErr) return fesErr;
      return null;
    }

    case "omikuji": {
      const events = Array.isArray(config.special_events)
        ? (config.special_events as OmikujiSpecialEvent[])
        : [];
      for (let i = 0; i < events.length; i++) {
        const ev = events[i];
        if (!Number.isInteger(ev.month) || ev.month < 1 || ev.month > 12) {
          return `特殊事件 #${i + 1}：月份須為 1 至 12 的整數。`;
        }
        if (!Number.isInteger(ev.day) || ev.day < 1 || ev.day > 31) {
          return `特殊事件 #${i + 1}：日期須為 1 至 31 的整數。`;
        }
        if (!(ev.message ?? "").trim()) {
          return `特殊事件 #${i + 1}：請輸入事件訊息。`;
        }
      }
      return null;
    }

    case "auto_reply": {
      const replies = Array.isArray(config.replies)
        ? (config.replies as AutoReplyRule[])
        : [];
      for (let i = 0; i < replies.length; i++) {
        const r = replies[i];
        const trigErr = validateTriggers(r.triggers, `一般回覆規則 #${i + 1}`);
        if (trigErr) return trigErr;
        if (!(r.reply ?? "").trim()) {
          return `一般回覆規則 #${i + 1}：請輸入回覆內容。`;
        }
        if (isInvalidProbability(r.probability ?? 1)) {
          return `一般回覆規則 #${i + 1}：觸發機率須介於 0 與 1 之間。`;
        }
      }

      const tagged = Array.isArray(config.tagged_replies)
        ? (config.tagged_replies as AutoReplyRule[])
        : [];
      for (let i = 0; i < tagged.length; i++) {
        const r = tagged[i];
        const trigErr = validateTriggers(r.triggers, `提及回覆規則 #${i + 1}`);
        if (trigErr) return trigErr;
        if (!(r.reply ?? "").trim()) {
          return `提及回覆規則 #${i + 1}：請輸入回覆內容。`;
        }
        if (isInvalidProbability(r.probability ?? 1)) {
          return `提及回覆規則 #${i + 1}：觸發機率須介於 0 與 1 之間。`;
        }
      }

      const stickers = Array.isArray(config.sticker_replies)
        ? (config.sticker_replies as AutoReplyStickerRule[])
        : [];
      for (let i = 0; i < stickers.length; i++) {
        const r = stickers[i];
        if (!isValidSnowflake(r.sticker_id)) {
          return `貼圖規則 #${i + 1}：請選擇或輸入有效的貼圖 ID。`;
        }
        const trigErr = validateTriggers(r.triggers, `貼圖規則 #${i + 1}`);
        if (trigErr) return trigErr;
        if (isInvalidProbability(r.probability ?? 1)) {
          return `貼圖規則 #${i + 1}：觸發機率須介於 0 與 1 之間。`;
        }
      }

      const special = Array.isArray(config.special_care)
        ? (config.special_care as AutoReplySpecialCareRule[])
        : [];
      for (let i = 0; i < special.length; i++) {
        const r = special[i];
        if (!isValidSnowflake(r.user_id)) {
          return `特定成員規則 #${i + 1}：請輸入有效的 Discord 使用者 ID。`;
        }
        if (!(r.reply ?? "").trim()) {
          return `特定成員規則 #${i + 1}：請輸入回覆內容或靜態圖片檔名。`;
        }
        if (isInvalidProbability(r.probability ?? 0.003)) {
          return `特定成員規則 #${i + 1}：觸發機率須介於 0 與 1 之間。`;
        }
      }

      const webhooks = Array.isArray(config.webhook_replies)
        ? (config.webhook_replies as AutoReplyWebhookRule[])
        : [];
      for (let i = 0; i < webhooks.length; i++) {
        const r = webhooks[i];
        if (!isValidSnowflake(r.webhook_user_id)) {
          return `Webhook 規則 #${i + 1}：請輸入有效的偽裝對象使用者 ID。`;
        }
        if (!isValidSnowflake(r.channel_id)) {
          return `Webhook 規則 #${i + 1}：請選擇目標文字頻道。`;
        }
        if (!(r.reply ?? "").trim()) {
          return `Webhook 規則 #${i + 1}：請輸入回覆內容。`;
        }
        if (isInvalidProbability(r.probability ?? 0.002)) {
          return `Webhook 規則 #${i + 1}：觸發機率須介於 0 與 1 之間。`;
        }
      }
      return null;
    }

    default:
      return null;
  }
}
