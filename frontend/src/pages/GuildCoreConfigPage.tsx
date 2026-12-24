import { useEffect, useMemo, useRef, useState } from "react";
import { Clock, Hash, RotateCcw, Save, Shield } from "lucide-react";
import { api, ApiError } from "../api/client";
import { ChannelSelect } from "../components/ChannelSelect";
import { ConfirmModal } from "../components/ConfirmModal";
import { RoleMultiSelect } from "../components/RoleMultiSelect";
import { useGuild } from "../context/useGuild";
import { useToast } from "../context/useToast";
import type {
  GuildCoreConfigDTO,
  GuildCoreConfigUpdateRequest,
  GuildResourcesResponse,
  Snowflake,
} from "../types/api";

const COMMON_TIMEZONES = [
  "Asia/Taipei",
  "Asia/Tokyo",
  "Asia/Hong_Kong",
  "Asia/Singapore",
  "UTC",
  "America/Los_Angeles",
  "America/New_York",
  "Europe/London",
];

function toCoreConfigForm(
  cfg: GuildCoreConfigDTO,
): GuildCoreConfigUpdateRequest {
  return {
    timezone: cfg.timezone || "Asia/Taipei",
    bot_playground_channel_id: cfg.bot_playground_channel_id,
    admin_channel_id: cfg.admin_channel_id,
    channel_log_channel_id: cfg.channel_log_channel_id,
    worker_channel_id: cfg.worker_channel_id,
    offtopic_channel_id: cfg.offtopic_channel_id,
    test_channel_id: cfg.test_channel_id,
    tts_channel_id: cfg.tts_channel_id,
    operator_role_ids: [...cfg.operator_role_ids],
    worker_role_ids: [...cfg.worker_role_ids],
  };
}

function CoreConfigEditor({
  guildId,
  initialConfig,
  resources,
  onSaved,
}: {
  guildId: Snowflake;
  initialConfig: GuildCoreConfigDTO;
  resources: GuildResourcesResponse;
  onSaved: (updated: GuildCoreConfigDTO) => void;
}) {
  const toast = useToast();
  const [form, setForm] = useState<GuildCoreConfigUpdateRequest>(() =>
    toCoreConfigForm(initialConfig),
  );
  const [savedForm, setSavedForm] = useState<GuildCoreConfigUpdateRequest>(() =>
    toCoreConfigForm(initialConfig),
  );
  const [saving, setSaving] = useState(false);
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false);

  const isMountedRef = useRef(true);
  const sessionGenRef = useRef(0);
  const saveLockRef = useRef(false);

  useEffect(() => {
    isMountedRef.current = true;
    sessionGenRef.current += 1;
    return () => {
      isMountedRef.current = false;
      sessionGenRef.current += 1;
    };
  }, [guildId]);

  const isDirty = useMemo(
    () => JSON.stringify(form) !== JSON.stringify(savedForm),
    [form, savedForm],
  );

  useEffect(() => {
    if (!isDirty) return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [isDirty]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guildId || saveLockRef.current) return;
    const gen = sessionGenRef.current;
    saveLockRef.current = true;
    setSaving(true);
    try {
      const updated = await api.updateCoreConfig(guildId, form);
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      const nextSaved = toCoreConfigForm(updated);
      onSaved(updated);
      setForm(nextSaved);
      setSavedForm(nextSaved);
      toast.success("已儲存核心設定並立即套用至機器人。");
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError
          ? err.message
          : "儲存核心設定失敗，請檢查輸入內容。",
      );
    } finally {
      saveLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setSaving(false);
      }
    }
  };

  return (
    <>
      <form onSubmit={(e) => void handleSave(e)} className="space-y-6">
        {/* Timezone */}
        <section className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
          <div className="mb-4 flex items-center gap-2">
            <Clock className="h-5 w-5 text-amber-400" />
            <div>
              <h2 className="text-base font-semibold text-[#f2f3f5]">
                伺服器時區
              </h2>
              <p className="text-xs text-[#949ba4]">
                用於解析與顯示排程訊息、語音預約踢出、定時提醒與每日抽籤重設時間。
              </p>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-sm font-medium text-[#dbdee1]">
                常用時區快選
              </label>
              <select
                value={
                  COMMON_TIMEZONES.includes(form.timezone)
                    ? form.timezone
                    : "__custom__"
                }
                onChange={(e) => {
                  if (e.target.value !== "__custom__") {
                    setForm((prev) => ({ ...prev, timezone: e.target.value }));
                  }
                  e.currentTarget.blur();
                }}
                className="w-full rounded-lg border border-[#3f4147] bg-[#1e1f22] px-3 py-2 text-sm text-[#f2f3f5] focus-visible:border-[#5865f2] focus:outline-none"
              >
                {COMMON_TIMEZONES.map((tz) => (
                  <option key={tz} value={tz}>
                    {tz}
                  </option>
                ))}
                {!COMMON_TIMEZONES.includes(form.timezone) && (
                  <option value="__custom__">自訂（{form.timezone}）</option>
                )}
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-sm font-medium text-[#dbdee1]">
                IANA 時區名稱
              </label>
              <input
                type="text"
                value={form.timezone}
                onChange={(e) =>
                  setForm((prev) => ({
                    ...prev,
                    timezone: e.target.value.trim(),
                  }))
                }
                placeholder="Asia/Taipei"
                className="w-full rounded-lg border border-[#3f4147] bg-[#1e1f22] px-3 py-2 font-mono text-sm text-[#f2f3f5] focus:border-[#5865f2] focus:outline-none"
              />
            </div>
          </div>
        </section>

        {/* Core Channels */}
        <section className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
          <div className="mb-4 flex items-center gap-2">
            <Hash className="h-5 w-5 text-sky-400" />
            <div>
              <h2 className="text-base font-semibold text-[#f2f3f5]">
                核心頻道對應
              </h2>
              <p className="text-xs text-[#949ba4]">
                指定各功能預設使用的文字頻道；個別模組也可在模組設定中覆寫特定頻道。
              </p>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <ChannelSelect
              label="機器人遊樂場頻道"
              textChannels={resources.text_channels}
              value={form.bot_playground_channel_id}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, bot_playground_channel_id: v }))
              }
              helperText="在此頻道中可免除抽卡、抽籤、趣味禁言等頻率限制。"
            />
            <ChannelSelect
              label="管理頻道"
              textChannels={resources.text_channels}
              value={form.admin_channel_id}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, admin_channel_id: v }))
              }
              helperText="管理頻道 Webhook 提醒模組預設監聽此頻道。"
            />
            <ChannelSelect
              label="頻道備份紀錄頻道"
              textChannels={resources.text_channels}
              value={form.channel_log_channel_id}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, channel_log_channel_id: v }))
              }
              helperText="刪除頻道或手動備份對話時，紀錄檔將傳送至此頻道。"
            />
            <ChannelSelect
              label="工作人員頻道"
              textChannels={resources.text_channels}
              value={form.worker_channel_id}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, worker_channel_id: v }))
              }
              helperText="語音頻道錄音模組預設將音檔輸出至此頻道。"
            />
            <ChannelSelect
              label="閒聊頻道（Off-Topic）"
              textChannels={resources.text_channels}
              value={form.offtopic_channel_id}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, offtopic_channel_id: v }))
              }
              helperText="定時問候與上線提醒的預設參考頻道。"
            />
            <ChannelSelect
              label="測試／除錯頻道"
              textChannels={resources.text_channels}
              value={form.test_channel_id}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, test_channel_id: v }))
              }
              helperText="服務健康檢查模組的預設通知頻道。"
            />
            <ChannelSelect
              label="自動回覆排除頻道（原 TTS 頻道）"
              textChannels={resources.text_channels}
              value={form.tts_channel_id}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, tts_channel_id: v }))
              }
              helperText="自動回覆模組預設會忽略此頻道的訊息，不會在此觸發自動回覆（此欄位不包含語音朗讀功能）。"
            />
          </div>
        </section>

        {/* Roles */}
        <section className="rounded-xl border border-[#3f4147] bg-[#2b2d31] p-5">
          <div className="mb-4 flex items-center gap-2">
            <Shield className="h-5 w-5 text-emerald-400" />
            <div>
              <h2 className="text-base font-semibold text-[#f2f3f5]">
                權限身分組
              </h2>
              <p className="text-xs text-[#949ba4]">
                Discord 伺服器管理員與全域開發者預設擁有完整權限；此處可額外授權指定身分組使用特定管理指令。
              </p>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <RoleMultiSelect
              label="操作者身分組（Operator）"
              roles={resources.roles}
              values={form.operator_role_ids}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, operator_role_ids: v }))
              }
              helperText="可使用 /delete channel、/record 與 /record-channel 等操作者指令。"
            />
            <RoleMultiSelect
              label="工作人員身分組（Worker）"
              roles={resources.roles}
              values={form.worker_role_ids}
              onChange={(v) =>
                setForm((prev) => ({ ...prev, worker_role_ids: v }))
              }
              helperText="可使用工作人員等級指令（如 /enrich send 與 /enrich list）。"
            />
          </div>
        </section>

        <div className="flex flex-wrap items-center justify-end gap-3">
          {isDirty && (
            <>
              <span className="text-xs font-medium text-amber-300">
                尚有未儲存的變更
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => setConfirmDiscardOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#2b2d31] px-4 py-2.5 text-sm font-medium text-[#dbdee1] ring-1 ring-[#3f4147] transition hover:bg-[#35373c] disabled:opacity-50"
              >
                <RotateCcw className="h-4 w-4" />
                捨棄變更
              </button>
            </>
          )}
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-lg bg-[#5865f2] px-5 py-2.5 text-sm font-semibold text-white shadow-md transition hover:bg-[#4752c4] disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Save className="h-4 w-4" />
            {saving ? "儲存中..." : "儲存核心設定"}
          </button>
        </div>
      </form>

      <ConfirmModal
        open={confirmDiscardOpen}
        title="捨棄未儲存的變更"
        description="您有尚未儲存的核心設定變更，確定要重設回上次儲存的內容嗎？"
        confirmLabel="捨棄變更"
        danger
        onConfirm={() => {
          setForm(structuredClone(savedForm));
          setConfirmDiscardOpen(false);
        }}
        onCancel={() => setConfirmDiscardOpen(false)}
      />
    </>
  );
}

export function GuildCoreConfigPage() {
  const { guildId, overview, resources, loading, errorMsg, updateCoreConfig } =
    useGuild();

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-40 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]" />
        <div className="h-72 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]" />
      </div>
    );
  }

  if (errorMsg || !overview || !resources) {
    return (
      <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-200">
        {errorMsg ?? "無法載入伺服器資源。"}
      </div>
    );
  }

  return (
    <CoreConfigEditor
      key={overview.guild_id}
      guildId={guildId}
      initialConfig={overview.core_config}
      resources={resources}
      onSaved={updateCoreConfig}
    />
  );
}
