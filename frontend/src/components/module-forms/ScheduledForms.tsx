import { Plus, Trash2 } from "lucide-react";
import { ChannelSelect } from "../ChannelSelect";
import {
  MAX_HEALTH_ENDPOINTS,
  type CountdownItem,
  type CustomRoutineItem,
  type HealthConfig,
  type RoutineKind,
  type RoutineManageConfig,
  type RoutineMessageConfig,
} from "../../types/api";
import {
  INPUT_CLASS,
  LABEL_CLASS,
  asBool,
  asKeyedList,
  asNum,
  asNumberList,
  asSnowflake,
  asStringList,
  createItemKey,
  isValidPublicHttpUrlSyntax,
  isValidSnowflake,
  makeFieldSetter,
  type Keyed,
  type ModuleConfigFormProps,
} from "./helpers";
import {
  HourGridPicker,
  NumberInput,
  SnowflakeCsvInput,
  StringListEditor,
  ToggleRow,
} from "./shared";

const KNOWN_ROUTINE_KINDS: readonly RoutineKind[] = [
  "daily",
  "countdown",
  "anniversary",
  "one_time",
];

const ROUTINE_KIND_DESCRIPTIONS: Record<RoutineKind, string> = {
  daily: "每天在指定的執行小時發送固定訊息（不需目標日期）。",
  countdown:
    "目標日前每天發送倒數，目標當日自動改發「今天是…」（可用 {days}、{date}）。",
  anniversary:
    "每年於目標日期的相同月日發送一次（可用 {years} 顯示週年數）。",
  one_time: "僅於目標日期當天的指定執行小時發送，過期後不再發送。",
};

function createRoutineId(): string {
  return `routine_${createItemKey().slice(0, 8)}`;
}

export function HealthModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<HealthConfig>(config, onChange);
  const endpoints = asStringList(config.endpoints);
  const scheduleHours = asNumberList(config.schedule_hours, [0, 8, 16]);

  return (
    <div className="space-y-4">
      <ChannelSelect
        label="健康檢查通知頻道"
        textChannels={resources.text_channels}
        value={asSnowflake(config.channel_id)}
        onChange={(v) => setField("channel_id", v)}
        helperText="留空時將改用核心設定的「測試／除錯頻道」。"
      />
      <div>
        <StringListEditor
          label="檢查端點網址"
          values={endpoints}
          onChange={(next) => setField("endpoints", next)}
          maxItems={MAX_HEALTH_ENDPOINTS}
          addLabel="新增端點"
          defaultNewValue="https://"
          placeholder="https://example.com/health"
          inputType="url"
          mono
          deleteAriaPrefix="刪除檢查端點"
          validateItem={(url) =>
            isValidPublicHttpUrlSyntax(url)
              ? null
              : "請輸入完整的公開 http:// 或 https:// 網址（例如：https://example.com/health）。"
          }
        />
        <p className="mt-1.5 text-xs text-[#949ba4]">
          基於安全防護，僅允許公開的 http:// 或 https:// 網址，系統會自動封鎖私有網路與本機位址。
        </p>
      </div>
      <HourGridPicker
        label="每日排程檢查小時（依伺服器時區）"
        hours={scheduleHours}
        onChange={(v) => setField("schedule_hours", v)}
      />
    </div>
  );
}

export function RoutineManageModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<RoutineManageConfig>(config, onChange);
  const countdowns = asKeyedList<CountdownItem>(config.countdowns);

  const updateCountdowns = (next: Keyed<CountdownItem>[]) => {
    setField("countdowns", next);
  };

  return (
    <div className="space-y-3">
      <p className="text-xs text-[#949ba4]">
        每日午夜自動依據目標日期更新頻道名稱，範本中可使用{" "}
        <code className="rounded bg-[#1e1f22] px-1.5 py-0.5 text-indigo-300">
          {"{days}"}
        </code>{" "}
        代表剩餘天數（最多 20 組）。
      </p>
      {countdowns.map((item, idx) => {
        const invalidChannel = !isValidSnowflake(item.channel_id);
        const invalidDate = !/^\d{4}-\d{2}-\d{2}$/.test(item.target_date ?? "");
        const missingTemplate = !(item.template ?? "").trim();

        return (
          <div
            key={item._key}
            className="space-y-3 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[#949ba4]">
                倒數頻道 #{idx + 1}
              </span>
              <button
                type="button"
                onClick={() =>
                  updateCountdowns(
                    countdowns.filter((c) => c._key !== item._key),
                  )
                }
                className="rounded p-1 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                aria-label={`刪除倒數頻道 #${idx + 1}`}
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <ChannelSelect
                  label="目標頻道（語音或文字）"
                  mode="both"
                  textChannels={resources.text_channels}
                  voiceChannels={resources.voice_channels}
                  value={item.channel_id || null}
                  onChange={(channel_id) =>
                    updateCountdowns(
                      countdowns.map((c) =>
                        c._key === item._key
                          ? { ...c, channel_id: channel_id ?? "" }
                          : c,
                      ),
                    )
                  }
                />
                {invalidChannel && (
                  <p className="mt-1 text-xs text-[#f27474]">請選擇目標頻道。</p>
                )}
              </div>
              <div>
                <label className={LABEL_CLASS}>目標日期（YYYY-MM-DD）</label>
                <input
                  type="date"
                  value={item.target_date ?? ""}
                  onChange={(e) =>
                    updateCountdowns(
                      countdowns.map((c) =>
                        c._key === item._key
                          ? { ...c, target_date: e.target.value }
                          : c,
                      ),
                    )
                  }
                  className={`${INPUT_CLASS}${invalidDate ? " border-[#da373c]" : ""}`}
                />
                {invalidDate && (
                  <p className="mt-1 text-xs text-[#f27474]">
                    請選擇有效的目標日期（YYYY-MM-DD）。
                  </p>
                )}
              </div>
            </div>
            <div>
              <label className={LABEL_CLASS}>頻道名稱範本</label>
              <input
                type="text"
                maxLength={100}
                value={item.template ?? ""}
                onChange={(e) =>
                  updateCountdowns(
                    countdowns.map((c) =>
                      c._key === item._key
                        ? { ...c, template: e.target.value }
                        : c,
                    ),
                  )
                }
                placeholder="例如：距離活動還有 {days} 天"
                className={`${INPUT_CLASS}${missingTemplate ? " border-[#da373c]" : ""}`}
              />
              {missingTemplate && (
                <p className="mt-1 text-xs text-[#f27474]">
                  請輸入頻道名稱範本，留空將無法儲存。
                </p>
              )}
            </div>
          </div>
        );
      })}
      <button
        type="button"
        disabled={countdowns.length >= 20}
        onClick={() =>
          updateCountdowns([
            ...countdowns,
            {
              _key: createItemKey(),
              channel_id:
                resources.voice_channels[0]?.id ??
                resources.text_channels[0]?.id ??
                "",
              target_date: new Date().toISOString().slice(0, 10),
              template: "倒數 {days} 天",
            },
          ])
        }
        className="inline-flex items-center gap-1.5 rounded-lg border border-dashed border-[#4e5058] px-3.5 py-2 text-xs font-medium text-[#dbdee1] hover:border-[#5865f2] hover:text-white disabled:opacity-50"
      >
        <Plus className="h-3.5 w-3.5" />
        新增倒數頻道
      </button>
    </div>
  );
}

export function RoutineMessageModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<RoutineMessageConfig>(config, onChange);
  const routines = asKeyedList<CustomRoutineItem>(config.custom_routines);
  const greetingHour = asNum(config.greeting_hour, 9);
  const badGreetingHour = greetingHour < 0 || greetingHour > 23;

  const updateRoutines = (next: Keyed<CustomRoutineItem>[]) => {
    setField("custom_routines", next);
  };

  return (
    <div className="space-y-4">
      <ToggleRow
        label="啟用每日早安問候"
        description="於指定小時在指定頻道發送每日早安問候訊息。"
        checked={asBool(config.greeting_enabled, false)}
        onChange={(v) => setField("greeting_enabled", v)}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <ChannelSelect
          label="早安問候頻道"
          textChannels={resources.text_channels}
          value={asSnowflake(config.greeting_channel_id)}
          onChange={(v) => setField("greeting_channel_id", v)}
        />
        <div>
          <label className={LABEL_CLASS}>早安問候時間（0–23 時）</label>
          <NumberInput
            min={0}
            max={23}
            step={1}
            value={greetingHour}
            fallback={9}
            ariaLabel="早安問候時間"
            invalid={badGreetingHour}
            onChange={(v) => setField("greeting_hour", v)}
          />
        </div>
      </div>

      <div className="border-t border-[#3f4147] pt-4">
        <div className="mb-3 flex items-center justify-between">
          <span className="text-sm font-semibold text-[#f2f3f5]">
            自訂定時提醒 ({routines.length}/50)
          </span>
          <button
            type="button"
            disabled={routines.length >= 50}
            onClick={() =>
              updateRoutines([
                ...routines,
                {
                  _key: createItemKey(),
                  id: createRoutineId(),
                  name: "新提醒任務",
                  channel_id: resources.text_channels[0]?.id ?? "",
                  hours: [9],
                  message: "",
                  target_date: null,
                  event_days: 0,
                  mention_user_ids: [],
                  kind: "daily",
                },
              ])
            }
            className="inline-flex items-center gap-1 rounded-md bg-[#35373c] px-2.5 py-1 text-xs text-[#f2f3f5] hover:bg-[#404249] disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            新增提醒任務
          </button>
        </div>
        <div className="space-y-3">
          {routines.map((item, idx) => {
            const missingName = !(item.name ?? "").trim();
            const invalidChannel = !isValidSnowflake(item.channel_id);
            const missingHours = (item.hours ?? []).length === 0;
            const missingMessage = !(item.message ?? "").trim();
            const needsTargetDate = item.kind !== "daily";
            const invalidTargetDate =
              (needsTargetDate &&
                !/^\d{4}-\d{2}-\d{2}$/.test(item.target_date ?? "")) ||
              (!needsTargetDate &&
                Boolean(item.target_date) &&
                !/^\d{4}-\d{2}-\d{2}$/.test(item.target_date ?? ""));
            const unknownKind =
              Boolean(item.kind) && !KNOWN_ROUTINE_KINDS.includes(item.kind);

            return (
              <div
                key={item._key}
                className="space-y-3 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#949ba4]">
                    任務 #{idx + 1}（ID：{item.id}）
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      updateRoutines(
                        routines.filter((r) => r._key !== item._key),
                      )
                    }
                    className="rounded p-1 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                    aria-label={`刪除提醒任務 #${idx + 1}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <label className={LABEL_CLASS}>任務名稱</label>
                    <input
                      type="text"
                      maxLength={100}
                      value={item.name ?? ""}
                      onChange={(e) =>
                        updateRoutines(
                          routines.map((r) =>
                            r._key === item._key
                              ? { ...r, name: e.target.value }
                              : r,
                          ),
                        )
                      }
                      className={`${INPUT_CLASS}${missingName ? " border-[#da373c]" : ""}`}
                    />
                    {missingName && (
                      <p className="mt-1 text-xs text-[#f27474]">
                        請輸入任務名稱。
                      </p>
                    )}
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>類型</label>
                    <select
                      value={item.kind}
                      onChange={(e) =>
                        updateRoutines(
                          routines.map((r) =>
                            r._key === item._key
                              ? { ...r, kind: e.target.value as RoutineKind }
                              : r,
                          ),
                        )
                      }
                      className={INPUT_CLASS}
                    >
                      {unknownKind && (
                        <option value={item.kind}>
                          未知類型（{item.kind}）
                        </option>
                      )}
                      <option value="daily">每日定時</option>
                      <option value="countdown">倒數計時</option>
                      <option value="anniversary">週年紀念</option>
                      <option value="one_time">單次提醒</option>
                    </select>
                    {!unknownKind && (
                      <p className="mt-1 text-xs text-[#949ba4]">
                        {ROUTINE_KIND_DESCRIPTIONS[item.kind]}
                      </p>
                    )}
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>
                      {needsTargetDate ? "目標日期（必填）" : "目標日期（選填）"}
                    </label>
                    <input
                      type="date"
                      required={needsTargetDate}
                      value={item.target_date ?? ""}
                      onChange={(e) =>
                        updateRoutines(
                          routines.map((r) =>
                            r._key === item._key
                              ? { ...r, target_date: e.target.value || null }
                              : r,
                          ),
                        )
                      }
                      className={`${INPUT_CLASS}${invalidTargetDate ? " border-[#da373c]" : ""}`}
                    />
                    {invalidTargetDate && (
                      <p className="mt-1 text-xs text-[#f27474]">
                        請選擇有效的目標日期（YYYY-MM-DD）。
                      </p>
                    )}
                  </div>
                </div>
                {item.kind === "countdown" && (
                  <div>
                    <label className={LABEL_CLASS}>
                      多日活動天數（選填，0–7 天）
                    </label>
                    <NumberInput
                      min={0}
                      max={7}
                      step={1}
                      value={item.event_days ?? 0}
                      fallback={0}
                      ariaLabel="多日活動天數"
                      onChange={(event_days) =>
                        updateRoutines(
                          routines.map((r) =>
                            r._key === item._key ? { ...r, event_days } : r,
                          ),
                        )
                      }
                    />
                    <p className="mt-1 text-xs text-[#949ba4]">
                      設為 2 以上時，目標當日起會自動顯示 Day 1、Day 2…；設為 0 或 1 時，目標當日將顯示「今天是（任務名稱）！」而不顯示「還有 0 天」。
                    </p>
                  </div>
                )}
                <div>
                  <ChannelSelect
                    label="發送頻道"
                    textChannels={resources.text_channels}
                    value={item.channel_id || null}
                    onChange={(channel_id) =>
                      updateRoutines(
                        routines.map((r) =>
                          r._key === item._key
                            ? { ...r, channel_id: channel_id ?? "" }
                            : r,
                        ),
                      )
                    }
                  />
                  {invalidChannel && (
                    <p className="mt-1 text-xs text-[#f27474]">
                      請選擇發送頻道。
                    </p>
                  )}
                </div>
                <div>
                  <HourGridPicker
                    label="執行小時（至少選取 1 個）"
                    hours={item.hours ?? [9]}
                    onChange={(hours) =>
                      updateRoutines(
                        routines.map((r) =>
                          r._key === item._key ? { ...r, hours } : r,
                        ),
                      )
                    }
                  />
                  {missingHours && (
                    <p className="mt-1 text-xs text-[#f27474]">
                      請至少選取 1 個執行小時。
                    </p>
                  )}
                </div>
                <div>
                  <label className={LABEL_CLASS}>發送訊息內容</label>
                  <textarea
                    rows={2}
                    maxLength={1900}
                    value={item.message ?? ""}
                    onChange={(e) =>
                      updateRoutines(
                        routines.map((r) =>
                          r._key === item._key
                            ? { ...r, message: e.target.value }
                            : r,
                        ),
                      )
                    }
                    placeholder="可使用 {days}、{years} 等變數（提及成員會自動附加於訊息末尾）"
                    className={`${INPUT_CLASS}${missingMessage ? " border-[#da373c]" : ""}`}
                  />
                  {missingMessage && (
                    <p className="mt-1 text-xs text-[#f27474]">
                      請輸入發送訊息內容，留空將無法儲存。
                    </p>
                  )}
                </div>
                <SnowflakeCsvInput
                  label="提及成員 ID（選填）"
                  values={item.mention_user_ids ?? []}
                  onChange={(mention_user_ids) =>
                    updateRoutines(
                      routines.map((r) =>
                        r._key === item._key ? { ...r, mention_user_ids } : r,
                      ),
                    )
                  }
                />
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
