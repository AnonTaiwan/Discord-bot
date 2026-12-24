import { Plus, Trash2 } from "lucide-react";
import { ChannelMultiSelect, ChannelSelect } from "../ChannelSelect";
import type {
  FunPunishConfig,
  GachaConfig,
  LottoConfig,
  OmikujiConfig,
  OmikujiSpecialEvent,
} from "../../types/api";
import {
  INPUT_CLASS,
  LABEL_CLASS,
  asBool,
  asKeyedList,
  asNum,
  asNumberList,
  asSnowflake,
  asSnowflakeList,
  asStr,
  createItemKey,
  makeFieldSetter,
  type Keyed,
  type ModuleConfigFormProps,
} from "./helpers";
import { NumberInput, SnowflakeCsvInput, ToggleRow } from "./shared";

export function FunPunishModuleForm({ config, onChange }: ModuleConfigFormProps) {
  const setField = makeFieldSetter<FunPunishConfig>(config, onChange);

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div>
        <label className={LABEL_CLASS}>頻率限制次數（1–100）</label>
        <NumberInput
          min={1}
          max={100}
          step={1}
          value={asNum(config.rate_limit_count, 3)}
          fallback={3}
          ariaLabel="頻率限制次數"
          onChange={(v) => setField("rate_limit_count", v)}
        />
      </div>
      <div>
        <label className={LABEL_CLASS}>頻率限制時間窗（秒，5–86400）</label>
        <NumberInput
          min={5}
          max={86400}
          step={1}
          value={asNum(config.rate_limit_window_sec, 60)}
          fallback={60}
          ariaLabel="頻率限制時間窗"
          onChange={(v) => setField("rate_limit_window_sec", v)}
        />
      </div>
    </div>
  );
}

export function GachaModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<GachaConfig>(config, onChange);
  const normalRates = asNumberList(config.normal_rates, [785, 185, 30]);
  const fesRates = asNumberList(config.fes_rates, [755, 185, 60]);
  const normalSum =
    (normalRates[0] ?? 0) + (normalRates[1] ?? 0) + (normalRates[2] ?? 0);
  const fesSum =
    (fesRates[0] ?? 0) + (fesRates[1] ?? 0) + (fesRates[2] ?? 0);
  const normalNonInt = normalRates.some((r) => !Number.isInteger(r) || r < 0);
  const fesNonInt = fesRates.some((r) => !Number.isInteger(r) || r < 0);
  const emojiN = asStr(config.emoji_n, "🟦");
  const emojiR = asStr(config.emoji_r, "🟨");
  const emojiSr = asStr(config.emoji_sr, "🟪");
  const missingEmojiN = !emojiN.trim();
  const missingEmojiR = !emojiR.trim();
  const missingEmojiSr = !emojiSr.trim();

  const updateRate = (
    field: "normal_rates" | "fes_rates",
    arr: number[],
    idx: number,
    val: number,
  ) => {
    const next: [number, number, number] = [
      arr[0] ?? 0,
      arr[1] ?? 0,
      arr[2] ?? 0,
    ];
    next[idx] = val;
    setField(field, next);
  };

  return (
    <div className="space-y-4">
      <ToggleRow
        label="限制僅於機器人遊樂場頻道使用"
        checked={asBool(config.restrict_to_playground, false)}
        onChange={(v) => setField("restrict_to_playground", v)}
      />
      <ChannelMultiSelect
        label="額外允許的文字頻道"
        textChannels={resources.text_channels}
        values={asSnowflakeList(config.allowed_channel_ids)}
        onChange={(v) => setField("allowed_channel_ids", v)}
      />
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label className={LABEL_CLASS}>N 稀有度表情符號</label>
          <input
            type="text"
            maxLength={100}
            value={emojiN}
            onChange={(e) => setField("emoji_n", e.target.value)}
            className={`${INPUT_CLASS}${missingEmojiN ? " border-[#da373c]" : ""}`}
          />
          {missingEmojiN && (
            <p className="mt-1 text-xs text-[#f27474]">請輸入表情符號。</p>
          )}
        </div>
        <div>
          <label className={LABEL_CLASS}>R 稀有度表情符號</label>
          <input
            type="text"
            maxLength={100}
            value={emojiR}
            onChange={(e) => setField("emoji_r", e.target.value)}
            className={`${INPUT_CLASS}${missingEmojiR ? " border-[#da373c]" : ""}`}
          />
          {missingEmojiR && (
            <p className="mt-1 text-xs text-[#f27474]">請輸入表情符號。</p>
          )}
        </div>
        <div>
          <label className={LABEL_CLASS}>SR 稀有度表情符號</label>
          <input
            type="text"
            maxLength={100}
            value={emojiSr}
            onChange={(e) => setField("emoji_sr", e.target.value)}
            className={`${INPUT_CLASS}${missingEmojiSr ? " border-[#da373c]" : ""}`}
          />
          {missingEmojiSr && (
            <p className="mt-1 text-xs text-[#f27474]">請輸入表情符號。</p>
          )}
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-[#3f4147] bg-[#232428] p-3.5">
          <div className="mb-2 text-xs font-semibold text-[#dbdee1]">
            普通池權重（N / R / SR，限整數）
          </div>
          <div className="grid grid-cols-3 gap-2">
            {["N", "R", "SR"].map((tier, idx) => (
              <div key={tier}>
                <label className="mb-1 block text-xs text-[#949ba4]">
                  {tier}
                </label>
                <NumberInput
                  min={0}
                  step={1}
                  integerOnly
                  value={normalRates[idx] ?? 0}
                  fallback={0}
                  ariaLabel={`普通池 ${tier} 權重`}
                  onChange={(val) =>
                    updateRate("normal_rates", normalRates, idx, val)
                  }
                />
              </div>
            ))}
          </div>
          {normalNonInt && (
            <p className="mt-2 text-xs text-[#f27474]">
              權重須為大於等於 0 的整數。
            </p>
          )}
          {normalSum <= 0 && (
            <p className="mt-2 text-xs text-[#f27474]">
              三項權重總和須大於 0。
            </p>
          )}
        </div>
        <div className="rounded-lg border border-[#3f4147] bg-[#232428] p-3.5">
          <div className="mb-2 text-xs font-semibold text-[#dbdee1]">
            FES 池權重（N / R / SR，限整數）
          </div>
          <div className="grid grid-cols-3 gap-2">
            {["N", "R", "SR"].map((tier, idx) => (
              <div key={tier}>
                <label className="mb-1 block text-xs text-[#949ba4]">
                  {tier}
                </label>
                <NumberInput
                  min={0}
                  step={1}
                  integerOnly
                  value={fesRates[idx] ?? 0}
                  fallback={0}
                  ariaLabel={`FES 池 ${tier} 權重`}
                  onChange={(val) =>
                    updateRate("fes_rates", fesRates, idx, val)
                  }
                />
              </div>
            ))}
          </div>
          {fesNonInt && (
            <p className="mt-2 text-xs text-[#f27474]">
              權重須為大於等於 0 的整數。
            </p>
          )}
          {fesSum <= 0 && (
            <p className="mt-2 text-xs text-[#f27474]">
              三項權重總和須大於 0。
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

export function LottoModuleForm({ config, onChange }: ModuleConfigFormProps) {
  const setField = makeFieldSetter<LottoConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <ToggleRow
        label="僅限管理員與操作者管理抽籤池"
        description="開啟後，僅伺服器管理員與操作者可執行 /lotto add-user 與 remove-user。"
        checked={asBool(config.admin_only_manage, false)}
        onChange={(v) => setField("admin_only_manage", v)}
      />
      <div>
        <label className={LABEL_CLASS}>抽籤冷卻時間（秒，1–3600）</label>
        <NumberInput
          min={1}
          max={3600}
          step={1}
          value={asNum(config.rate_limit_sec, 5)}
          fallback={5}
          ariaLabel="抽籤冷卻時間"
          onChange={(v) => setField("rate_limit_sec", v)}
        />
      </div>
    </div>
  );
}

export function OmikujiModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<OmikujiConfig>(config, onChange);
  const specialEvents = asKeyedList<OmikujiSpecialEvent>(config.special_events);

  const updateEvents = (next: Keyed<OmikujiSpecialEvent>[]) => {
    setField("special_events", next);
  };

  return (
    <div className="space-y-4">
      <ToggleRow
        label="限制僅於機器人遊樂場頻道使用"
        checked={asBool(config.restrict_to_playground, false)}
        onChange={(v) => setField("restrict_to_playground", v)}
      />
      <ToggleRow
        label="抽到大凶時連動表揚紀錄"
        description="需同時啟用「成員表揚紀錄」模組才會生效。"
        checked={asBool(config.daikyo_commend_enabled, true)}
        onChange={(v) => setField("daikyo_commend_enabled", v)}
      />
      <ChannelMultiSelect
        label="額外允許的文字頻道"
        textChannels={resources.text_channels}
        values={asSnowflakeList(config.allowed_channel_ids)}
        onChange={(v) => setField("allowed_channel_ids", v)}
      />
      <ChannelSelect
        label="每日重設公告頻道"
        textChannels={resources.text_channels}
        value={asSnowflake(config.daily_reset_channel_id)}
        onChange={(v) => setField("daily_reset_channel_id", v)}
      />

      <div className="border-t border-[#3f4147] pt-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-medium text-[#dbdee1]">
            特殊日期事件（考季必中大吉／節日／生日）({specialEvents.length}/100)
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={specialEvents.length >= 100}
              onClick={() =>
                updateEvents([
                  ...specialEvents,
                  {
                    _key: createItemKey(),
                    month: 1,
                    day: 1,
                    message: "抽到的籤是：Daikichi，祝各位考生考試順利！",
                    pic_filename: "Daikichi.jpg",
                    forced_result: "Daikichi",
                    user_ids: [],
                  },
                ])
              }
              className="inline-flex items-center gap-1 rounded-md bg-amber-500/20 px-2.5 py-1 text-xs text-amber-200 hover:bg-amber-500/30 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" />
              新增考季大吉
            </button>
            <button
              type="button"
              disabled={specialEvents.length >= 100}
              onClick={() =>
                updateEvents([
                  ...specialEvents,
                  {
                    _key: createItemKey(),
                    month: 1,
                    day: 1,
                    message: "",
                    pic_filename: null,
                    forced_result: null,
                    user_ids: [],
                  },
                ])
              }
              className="inline-flex items-center gap-1 rounded-md bg-[#35373c] px-2.5 py-1 text-xs text-[#f2f3f5] hover:bg-[#404249] disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" />
              新增事件
            </button>
          </div>
        </div>
        <div className="space-y-3">
          {specialEvents.map((ev, idx) => {
            const badMonth = ev.month < 1 || ev.month > 12;
            const badDay = ev.day < 1 || ev.day > 31;
            const missingMessage = !(ev.message ?? "").trim();
            const picFilename = ev.pic_filename ?? "";
            const forcedResult = ev.forced_result ?? "";
            const unknownPicFile =
              Boolean(picFilename) &&
              !resources.omikuji_files.includes(picFilename);

            return (
              <div
                key={ev._key}
                className="space-y-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#949ba4]">
                    事件 #{idx + 1}
                    {forcedResult ? ` · 指定 ${forcedResult}` : ""}
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      updateEvents(
                        specialEvents.filter((item) => item._key !== ev._key),
                      )
                    }
                    className="rounded p-1 text-[#949ba4] hover:text-rose-300"
                    aria-label={`刪除特殊事件 #${idx + 1}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <label className={LABEL_CLASS}>月（1–12）</label>
                    <NumberInput
                      min={1}
                      max={12}
                      step={1}
                      value={ev.month}
                      fallback={1}
                      ariaLabel="月份"
                      invalid={badMonth}
                      onChange={(nextMonth) =>
                        updateEvents(
                          specialEvents.map((item) =>
                            item._key === ev._key
                              ? { ...item, month: nextMonth }
                              : item,
                          ),
                        )
                      }
                    />
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>日（1–31）</label>
                    <NumberInput
                      min={1}
                      max={31}
                      step={1}
                      value={ev.day}
                      fallback={1}
                      ariaLabel="日期"
                      invalid={badDay}
                      onChange={(nextDay) =>
                        updateEvents(
                          specialEvents.map((item) =>
                            item._key === ev._key
                              ? { ...item, day: nextDay }
                              : item,
                          ),
                        )
                      }
                    />
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>指定運勢（選填）</label>
                    <select
                      value={forcedResult}
                      onChange={(e) => {
                        const val = (e.target.value || null) as
                          | OmikujiSpecialEvent["forced_result"]
                          | null;
                        updateEvents(
                          specialEvents.map((item) =>
                            item._key === ev._key
                              ? { ...item, forced_result: val }
                              : item,
                          ),
                        );
                      }}
                      className={INPUT_CLASS}
                    >
                      <option value="">不指定（僅自訂訊息）</option>
                      <option value="Daikichi">Daikichi（大吉）</option>
                      <option value="Chukichi">Chukichi（中吉）</option>
                      <option value="Shokichi">Shokichi（小吉）</option>
                      <option value="Kichi">Kichi（吉）</option>
                      <option value="Suekichi">Suekichi（末吉）</option>
                      <option value="Kyo">Kyo（凶）</option>
                      <option value="Daikyo">Daikyo（大凶）</option>
                    </select>
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>附圖檔名（選填）</label>
                    {resources.omikuji_files.length > 0 ? (
                      <select
                        value={picFilename}
                        onChange={(e) =>
                          updateEvents(
                            specialEvents.map((item) =>
                              item._key === ev._key
                                ? {
                                    ...item,
                                    pic_filename: e.target.value || null,
                                  }
                                : item,
                            ),
                          )
                        }
                        className={INPUT_CLASS}
                      >
                        <option value="">不附圖片</option>
                        {unknownPicFile && (
                          <option value={picFilename}>
                            {picFilename}（目前目錄未找到）
                          </option>
                        )}
                        {resources.omikuji_files.map((f) => (
                          <option key={f} value={f}>
                            {f}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type="text"
                        value={picFilename}
                        onChange={(e) =>
                          updateEvents(
                            specialEvents.map((item) =>
                              item._key === ev._key
                                ? {
                                    ...item,
                                    pic_filename: e.target.value.trim() || null,
                                  }
                                : item,
                            ),
                          )
                        }
                        placeholder="僅限檔名，例如：event.png"
                        className={INPUT_CLASS}
                      />
                    )}
                  </div>
                </div>
                <div>
                  <label className={LABEL_CLASS}>事件訊息</label>
                  <textarea
                    rows={2}
                    maxLength={1900}
                    value={ev.message ?? ""}
                    onChange={(e) =>
                      updateEvents(
                        specialEvents.map((item) =>
                          item._key === ev._key
                            ? { ...item, message: e.target.value }
                            : item,
                        ),
                      )
                    }
                    placeholder="輸入此節日或生日事件的訊息內容"
                    className={`${INPUT_CLASS}${missingMessage ? " border-[#da373c]" : ""}`}
                  />
                  {missingMessage && (
                    <p className="mt-1 text-xs text-[#f27474]">
                      請輸入事件訊息，留空將無法儲存。
                    </p>
                  )}
                </div>
                <SnowflakeCsvInput
                  label="指定觸發的使用者 ID（留空代表所有人）"
                  values={ev.user_ids ?? []}
                  onChange={(user_ids) =>
                    updateEvents(
                      specialEvents.map((item) =>
                        item._key === ev._key ? { ...item, user_ids } : item,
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
