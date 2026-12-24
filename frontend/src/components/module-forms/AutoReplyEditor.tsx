import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { ChannelMultiSelect, ChannelSelect } from "../ChannelSelect";
import {
  MAX_AUTO_REPLY_TRIGGERS,
  MAX_AUTO_REPLY_TRIGGER_LEN,
  type AutoReplyRule,
  type AutoReplySpecialCareRule,
  type AutoReplyStickerRule,
  type AutoReplyWebhookRule,
  type Snowflake,
} from "../../types/api";
import {
  INPUT_CLASS,
  LABEL_CLASS,
  asKeyedList,
  asSnowflakeList,
  createItemKey,
  isValidSnowflake,
  type Keyed,
  type ModuleConfigFormProps,
} from "./helpers";
import { CommaListInput, NumberInput, SnowflakeCsvInput } from "./shared";

function isInvalidProbability(val: number | undefined): boolean {
  return val === undefined || !Number.isFinite(val) || val < 0 || val > 1;
}

function hasInvalidTriggers(triggers: string[] | undefined): boolean {
  const list = triggers ?? [];
  return (
    list.length === 0 ||
    list.length > MAX_AUTO_REPLY_TRIGGERS ||
    list.some((t) => t.length > MAX_AUTO_REPLY_TRIGGER_LEN)
  );
}

interface KeyedAutoReplyData {
  ignored_channel_ids: Snowflake[];
  replies: Keyed<AutoReplyRule>[];
  tagged_replies: Keyed<AutoReplyRule>[];
  sticker_replies: Keyed<AutoReplyStickerRule>[];
  special_care: Keyed<AutoReplySpecialCareRule>[];
  webhook_replies: Keyed<AutoReplyWebhookRule>[];
}

export function AutoReplyEditor({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const [tab, setTab] = useState<
    "replies" | "tagged" | "stickers" | "special" | "webhooks"
  >("replies");

  const data: KeyedAutoReplyData = {
    ignored_channel_ids: asSnowflakeList(config.ignored_channel_ids),
    replies: asKeyedList<AutoReplyRule>(config.replies),
    tagged_replies: asKeyedList<AutoReplyRule>(config.tagged_replies),
    sticker_replies: asKeyedList<AutoReplyStickerRule>(config.sticker_replies),
    special_care: asKeyedList<AutoReplySpecialCareRule>(config.special_care),
    webhook_replies: asKeyedList<AutoReplyWebhookRule>(config.webhook_replies),
  };

  const patch = (partial: Partial<KeyedAutoReplyData>) => {
    onChange({ ...data, ...partial });
  };

  const countRuleErrors = (items: Keyed<AutoReplyRule>[]) =>
    items.filter(
      (r) =>
        hasInvalidTriggers(r.triggers) ||
        !(r.reply ?? "").trim() ||
        isInvalidProbability(r.probability ?? 1),
    ).length;

  const tabErrors = {
    replies: countRuleErrors(data.replies),
    tagged: countRuleErrors(data.tagged_replies),
    stickers: data.sticker_replies.filter(
      (r) =>
        !isValidSnowflake(r.sticker_id) ||
        hasInvalidTriggers(r.triggers) ||
        isInvalidProbability(r.probability ?? 1),
    ).length,
    special: data.special_care.filter(
      (r) =>
        !isValidSnowflake(r.user_id) ||
        !(r.reply ?? "").trim() ||
        isInvalidProbability(r.probability ?? 0.003),
    ).length,
    webhooks: data.webhook_replies.filter(
      (r) =>
        !isValidSnowflake(r.webhook_user_id) ||
        !isValidSnowflake(r.channel_id) ||
        !(r.reply ?? "").trim() ||
        isInvalidProbability(r.probability ?? 0.002),
    ).length,
  };

  const renderRuleList = (
    field: "replies" | "tagged_replies",
    items: Keyed<AutoReplyRule>[],
  ) => (
    <div className="space-y-3">
      {items.map((rule, idx) => {
        const triggers = rule.triggers ?? [];
        const reply = rule.reply ?? "";
        const probability = rule.probability ?? 1;
        const missingTriggers = triggers.length === 0;
        const missingReply = !reply.trim();
        const badProb = isInvalidProbability(probability);

        return (
          <div
            key={rule._key}
            className="space-y-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[#949ba4]">
                規則 #{idx + 1}
              </span>
              <button
                type="button"
                onClick={() =>
                  patch({
                    [field]: items.filter((r) => r._key !== rule._key),
                  })
                }
                className="rounded p-1 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                aria-label={`刪除規則 #${idx + 1}`}
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <CommaListInput
                  label="觸發關鍵字（以逗號分隔）"
                  values={triggers}
                  maxItems={MAX_AUTO_REPLY_TRIGGERS}
                  maxItemLength={MAX_AUTO_REPLY_TRIGGER_LEN}
                  onChange={(nextTriggers) =>
                    patch({
                      [field]: items.map((r) =>
                        r._key === rule._key
                          ? { ...r, triggers: nextTriggers }
                          : r,
                      ),
                    })
                  }
                  placeholder="例如：早安, 安安"
                />
                {missingTriggers && (
                  <p className="mt-1 text-xs text-[#f27474]">
                    請至少輸入一個觸發關鍵字。
                  </p>
                )}
              </div>
              <div>
                <label className={LABEL_CLASS}>觸發機率（0–1）</label>
                <NumberInput
                  min={0}
                  max={1}
                  step="any"
                  value={probability}
                  fallback={1}
                  ariaLabel="觸發機率"
                  invalid={badProb}
                  onChange={(nextProb) =>
                    patch({
                      [field]: items.map((r) =>
                        r._key === rule._key
                          ? { ...r, probability: nextProb }
                          : r,
                      ),
                    })
                  }
                />
              </div>
            </div>
            <div>
              <label className={LABEL_CLASS}>回覆內容</label>
              <textarea
                rows={2}
                maxLength={1900}
                value={reply}
                onChange={(e) =>
                  patch({
                    [field]: items.map((r) =>
                      r._key === rule._key
                        ? { ...r, reply: e.target.value }
                        : r,
                    ),
                  })
                }
                placeholder="輸入要回覆的訊息內容"
                className={`${INPUT_CLASS}${missingReply ? " border-[#da373c]" : ""}`}
              />
              {missingReply && (
                <p className="mt-1 text-xs text-[#f27474]">
                  請輸入回覆內容，留空將無法儲存。
                </p>
              )}
            </div>
          </div>
        );
      })}
      <button
        type="button"
        disabled={items.length >= 100}
        onClick={() =>
          patch({
            [field]: [
              ...items,
              {
                _key: createItemKey(),
                triggers: ["關鍵字"],
                reply: "",
                probability: 1,
              },
            ],
          })
        }
        className="inline-flex items-center gap-1.5 rounded-lg border border-dashed border-[#4e5058] px-3.5 py-2 text-xs font-medium text-[#dbdee1] transition hover:border-[#5865f2] hover:text-white disabled:opacity-50"
      >
        <Plus className="h-3.5 w-3.5" />
        新增規則（上限 100 筆）
      </button>
    </div>
  );

  return (
    <div className="space-y-4">
      <ChannelMultiSelect
        label="忽略的文字頻道"
        textChannels={resources.text_channels}
        values={data.ignored_channel_ids}
        onChange={(ignored_channel_ids) => patch({ ignored_channel_ids })}
        helperText="機器人不會在這些頻道觸發自動回覆。"
      />

      <div className="flex flex-wrap gap-1.5 border-b border-[#3f4147] pb-2">
        {(
          [
            ["replies", `一般回覆 (${data.replies.length})`],
            ["tagged", `提及回覆 (${data.tagged_replies.length})`],
            ["stickers", `貼圖回覆 (${data.sticker_replies.length})`],
            ["special", `特定成員 (${data.special_care.length})`],
            ["webhooks", `Webhook 偽裝 (${data.webhook_replies.length})`],
          ] as const
        ).map(([key, label]) => {
          const errCount = tabErrors[key];
          return (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              title={
                errCount > 0 ? `此分頁有 ${errCount} 筆規則尚未填寫完整` : undefined
              }
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                tab === key
                  ? "bg-[#5865f2] text-white"
                  : "bg-[#232428] text-[#b5bac1] hover:bg-[#35373c] hover:text-white"
              }`}
            >
              <span>{label}</span>
              {errCount > 0 && (
                <span
                  aria-label={`${errCount} 筆待填`}
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none ${
                    tab === key
                      ? "bg-rose-500 text-white"
                      : "bg-rose-500/20 text-rose-300 ring-1 ring-rose-500/40"
                  }`}
                >
                  {errCount}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className={tab === "replies" ? undefined : "hidden"}>
        {renderRuleList("replies", data.replies)}
      </div>
      <div className={tab === "tagged" ? undefined : "hidden"}>
        {renderRuleList("tagged_replies", data.tagged_replies)}
      </div>

      <div className={tab === "stickers" ? "space-y-3" : "hidden"}>
          {data.sticker_replies.map((rule, idx) => {
            const stickerId = rule.sticker_id ?? "";
            const triggers = rule.triggers ?? [];
            const probability = rule.probability ?? 1;
            const invalidSticker = !isValidSnowflake(stickerId);
            const missingTriggers = triggers.length === 0;
            const badProb = isInvalidProbability(probability);
            const unknownSavedSticker =
              Boolean(stickerId) &&
              !resources.stickers.some((s) => s.id === stickerId);

            return (
              <div
                key={rule._key}
                className="space-y-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#949ba4]">
                    貼圖規則 #{idx + 1}
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      patch({
                        sticker_replies: data.sticker_replies.filter(
                          (r) => r._key !== rule._key,
                        ),
                      })
                    }
                    className="rounded p-1 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                    aria-label={`刪除貼圖規則 #${idx + 1}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className={LABEL_CLASS}>貼圖 ID</label>
                    {resources.stickers.length > 0 ? (
                      <select
                        value={stickerId}
                        onChange={(e) =>
                          patch({
                            sticker_replies: data.sticker_replies.map((r) =>
                              r._key === rule._key
                                ? { ...r, sticker_id: e.target.value }
                                : r,
                            ),
                          })
                        }
                        className={`${INPUT_CLASS}${invalidSticker ? " border-[#da373c]" : ""}`}
                      >
                        <option value="">請選擇貼圖</option>
                        {unknownSavedSticker && (
                          <option value={stickerId}>
                            未知貼圖 ({stickerId})
                          </option>
                        )}
                        {resources.stickers.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name} ({s.id})
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type="text"
                        value={stickerId}
                        onChange={(e) =>
                          patch({
                            sticker_replies: data.sticker_replies.map((r) =>
                              r._key === rule._key
                                ? { ...r, sticker_id: e.target.value.trim() }
                                : r,
                            ),
                          })
                        }
                        placeholder="輸入 Discord 貼圖 ID"
                        className={`${INPUT_CLASS} font-mono${invalidSticker ? " border-[#da373c]" : ""}`}
                      />
                    )}
                    {invalidSticker && (
                      <p className="mt-1 text-xs text-[#f27474]">
                        請選擇貼圖或輸入有效的 Discord 貼圖 ID（正整數）。
                      </p>
                    )}
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>觸發機率（0–1）</label>
                    <NumberInput
                      min={0}
                      max={1}
                      step="any"
                      value={probability}
                      fallback={1}
                      ariaLabel="觸發機率"
                      invalid={badProb}
                      onChange={(nextProb) =>
                        patch({
                          sticker_replies: data.sticker_replies.map((r) =>
                            r._key === rule._key
                              ? { ...r, probability: nextProb }
                              : r,
                          ),
                        })
                      }
                    />
                  </div>
                </div>
                <div>
                  <CommaListInput
                    label="觸發關鍵字（以逗號分隔）"
                    values={triggers}
                    maxItems={MAX_AUTO_REPLY_TRIGGERS}
                    maxItemLength={MAX_AUTO_REPLY_TRIGGER_LEN}
                    onChange={(nextTriggers) =>
                      patch({
                        sticker_replies: data.sticker_replies.map((r) =>
                          r._key === rule._key
                            ? { ...r, triggers: nextTriggers }
                            : r,
                        ),
                      })
                    }
                    placeholder="例如：早安, 安安"
                  />
                  {missingTriggers && (
                    <p className="mt-1 text-xs text-[#f27474]">
                      請至少輸入一個觸發關鍵字。
                    </p>
                  )}
                </div>
              </div>
            );
          })}
          <button
            type="button"
            disabled={data.sticker_replies.length >= 50}
            onClick={() =>
              patch({
                sticker_replies: [
                  ...data.sticker_replies,
                  {
                    _key: createItemKey(),
                    sticker_id: resources.stickers[0]?.id ?? "",
                    probability: 1,
                    triggers: ["關鍵字"],
                  },
                ],
              })
            }
            className="inline-flex items-center gap-1.5 rounded-lg border border-dashed border-[#4e5058] px-3.5 py-2 text-xs font-medium text-[#dbdee1] hover:border-[#5865f2] hover:text-white disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            新增貼圖規則
          </button>
      </div>

      <div className={tab === "special" ? "space-y-3" : "hidden"}>
          {data.special_care.map((rule, idx) => {
            const userId = rule.user_id ?? "";
            const reply = rule.reply ?? "";
            const probability = rule.probability ?? 0.003;
            const invalidUserId = !isValidSnowflake(userId);
            const missingReply = !reply.trim();
            const badProb = isInvalidProbability(probability);
            const unknownStaticFile =
              rule.is_media &&
              Boolean(reply) &&
              !resources.static_files.includes(reply);

            return (
              <div
                key={rule._key}
                className="space-y-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#949ba4]">
                    特定成員規則 #{idx + 1}
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      patch({
                        special_care: data.special_care.filter(
                          (r) => r._key !== rule._key,
                        ),
                      })
                    }
                    className="rounded p-1 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                    aria-label={`刪除特定成員規則 #${idx + 1}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <label className={LABEL_CLASS}>目標使用者 ID</label>
                    <input
                      type="text"
                      value={userId}
                      onChange={(e) =>
                        patch({
                          special_care: data.special_care.map((r) =>
                            r._key === rule._key
                              ? { ...r, user_id: e.target.value.trim() }
                              : r,
                          ),
                        })
                      }
                      placeholder="Discord 使用者 ID"
                      className={`${INPUT_CLASS} font-mono${invalidUserId ? " border-[#da373c]" : ""}`}
                    />
                    {invalidUserId && (
                      <p className="mt-1 text-xs text-[#f27474]">
                        請輸入有效的 Discord 使用者 ID（正整數）。
                      </p>
                    )}
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>觸發機率（0–1）</label>
                    <NumberInput
                      min={0}
                      max={1}
                      step="any"
                      value={probability}
                      fallback={0.003}
                      ariaLabel="觸發機率"
                      invalid={badProb}
                      onChange={(nextProb) =>
                        patch({
                          special_care: data.special_care.map((r) =>
                            r._key === rule._key
                              ? { ...r, probability: nextProb }
                              : r,
                          ),
                        })
                      }
                    />
                  </div>
                  <div className="flex items-end pb-2">
                    <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-[#dbdee1]">
                      <input
                        type="checkbox"
                        checked={Boolean(rule.is_media)}
                        onChange={(e) =>
                          patch({
                            special_care: data.special_care.map((r) =>
                              r._key === rule._key
                                ? { ...r, is_media: e.target.checked }
                                : r,
                            ),
                          })
                        }
                        className="h-4 w-4 rounded border-[#3f4147] bg-[#1e1f22] accent-[#5865f2]"
                      />
                      回覆靜態圖片檔案
                    </label>
                  </div>
                </div>
                <div>
                  <label className={LABEL_CLASS}>
                    {rule.is_media ? "靜態圖片檔名（僅限檔名）" : "回覆內容"}
                  </label>
                  {rule.is_media && resources.static_files.length > 0 ? (
                    <select
                      value={reply}
                      onChange={(e) =>
                        patch({
                          special_care: data.special_care.map((r) =>
                            r._key === rule._key
                              ? { ...r, reply: e.target.value }
                              : r,
                          ),
                        })
                      }
                      className={`${INPUT_CLASS}${missingReply ? " border-[#da373c]" : ""}`}
                    >
                      <option value="">請選擇靜態檔案</option>
                      {unknownStaticFile && (
                        <option value={reply}>{reply}（目前目錄未找到）</option>
                      )}
                      {resources.static_files.map((f) => (
                        <option key={f} value={f}>
                          {f}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      maxLength={1900}
                      value={reply}
                      onChange={(e) =>
                        patch({
                          special_care: data.special_care.map((r) =>
                            r._key === rule._key
                              ? { ...r, reply: e.target.value }
                              : r,
                          ),
                        })
                      }
                      placeholder={
                        rule.is_media ? "例如：example.png" : "輸入回覆文字內容"
                      }
                      className={`${INPUT_CLASS}${missingReply ? " border-[#da373c]" : ""}`}
                    />
                  )}
                  {missingReply && (
                    <p className="mt-1 text-xs text-[#f27474]">
                      {rule.is_media
                        ? "請選擇或輸入靜態圖片檔名。"
                        : "請輸入回覆內容，留空將無法儲存。"}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
          <button
            type="button"
            disabled={data.special_care.length >= 50}
            onClick={() =>
              patch({
                special_care: [
                  ...data.special_care,
                  {
                    _key: createItemKey(),
                    user_id: "",
                    reply: "",
                    is_media: false,
                    probability: 0.003,
                  },
                ],
              })
            }
            className="inline-flex items-center gap-1.5 rounded-lg border border-dashed border-[#4e5058] px-3.5 py-2 text-xs font-medium text-[#dbdee1] hover:border-[#5865f2] hover:text-white disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            新增特定成員規則
          </button>
      </div>

      <div className={tab === "webhooks" ? "space-y-3" : "hidden"}>
          {data.webhook_replies.map((rule, idx) => {
            const webhookUserId = rule.webhook_user_id ?? "";
            const channelId = rule.channel_id ?? "";
            const reply = rule.reply ?? "";
            const probability = rule.probability ?? 0.002;
            const invalidUserId = !isValidSnowflake(webhookUserId);
            const invalidChannelId = !isValidSnowflake(channelId);
            const missingReply = !reply.trim();
            const badProb = isInvalidProbability(probability);

            return (
              <div
                key={rule._key}
                className="space-y-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#949ba4]">
                    Webhook 規則 #{idx + 1}
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      patch({
                        webhook_replies: data.webhook_replies.filter(
                          (r) => r._key !== rule._key,
                        ),
                      })
                    }
                    className="rounded p-1 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                    aria-label={`刪除 Webhook 規則 #${idx + 1}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <label className={LABEL_CLASS}>偽裝對象使用者 ID</label>
                    <input
                      type="text"
                      value={webhookUserId}
                      onChange={(e) =>
                        patch({
                          webhook_replies: data.webhook_replies.map((r) =>
                            r._key === rule._key
                              ? { ...r, webhook_user_id: e.target.value.trim() }
                              : r,
                          ),
                        })
                      }
                      placeholder="Discord 使用者 ID"
                      className={`${INPUT_CLASS} font-mono${invalidUserId ? " border-[#da373c]" : ""}`}
                    />
                    {invalidUserId && (
                      <p className="mt-1 text-xs text-[#f27474]">
                        請輸入有效的 Discord 使用者 ID（正整數）。
                      </p>
                    )}
                  </div>
                  <div>
                    <ChannelSelect
                      label="目標文字頻道"
                      textChannels={resources.text_channels}
                      value={channelId || null}
                      onChange={(nextChannelId) =>
                        patch({
                          webhook_replies: data.webhook_replies.map((r) =>
                            r._key === rule._key
                              ? { ...r, channel_id: nextChannelId ?? "" }
                              : r,
                          ),
                        })
                      }
                    />
                    {invalidChannelId && (
                      <p className="mt-1 text-xs text-[#f27474]">
                        請選擇目標文字頻道。
                      </p>
                    )}
                  </div>
                  <div>
                    <label className={LABEL_CLASS}>觸發機率（0–1）</label>
                    <NumberInput
                      min={0}
                      max={1}
                      step="any"
                      value={probability}
                      fallback={0.002}
                      ariaLabel="觸發機率"
                      invalid={badProb}
                      onChange={(nextProb) =>
                        patch({
                          webhook_replies: data.webhook_replies.map((r) =>
                            r._key === rule._key
                              ? { ...r, probability: nextProb }
                              : r,
                          ),
                        })
                      }
                    />
                  </div>
                </div>
                <div>
                  <label className={LABEL_CLASS}>回覆內容</label>
                  <input
                    type="text"
                    maxLength={1900}
                    value={reply}
                    onChange={(e) =>
                      patch({
                        webhook_replies: data.webhook_replies.map((r) =>
                          r._key === rule._key
                            ? { ...r, reply: e.target.value }
                            : r,
                        ),
                      })
                    }
                    placeholder="輸入回覆文字內容"
                    className={`${INPUT_CLASS}${missingReply ? " border-[#da373c]" : ""}`}
                  />
                  {missingReply && (
                    <p className="mt-1 text-xs text-[#f27474]">
                      請輸入回覆內容，留空將無法儲存。
                    </p>
                  )}
                </div>
                <SnowflakeCsvInput
                  label="忽略的發言者 ID（選填）"
                  values={rule.ignore_user_ids ?? []}
                  onChange={(ignore_user_ids) =>
                    patch({
                      webhook_replies: data.webhook_replies.map((r) =>
                        r._key === rule._key ? { ...r, ignore_user_ids } : r,
                      ),
                    })
                  }
                />
              </div>
            );
          })}
          <button
            type="button"
            disabled={data.webhook_replies.length >= 50}
            onClick={() =>
              patch({
                webhook_replies: [
                  ...data.webhook_replies,
                  {
                    _key: createItemKey(),
                    webhook_user_id: "",
                    channel_id: resources.text_channels[0]?.id ?? "",
                    reply: "",
                    probability: 0.002,
                    ignore_user_ids: [],
                  },
                ],
              })
            }
            className="inline-flex items-center gap-1.5 rounded-lg border border-dashed border-[#4e5058] px-3.5 py-2 text-xs font-medium text-[#dbdee1] hover:border-[#5865f2] hover:text-white disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            新增 Webhook 規則
          </button>
      </div>
    </div>
  );
}
