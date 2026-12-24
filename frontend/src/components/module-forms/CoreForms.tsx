import { Info } from "lucide-react";
import { ChannelMultiSelect } from "../ChannelSelect";
import type {
  SayConfig,
  TraceLinkWarningConfig,
  VoiceConfig,
} from "../../types/api";
import {
  INPUT_CLASS,
  LABEL_CLASS,
  asBool,
  asSnowflake,
  asSnowflakeList,
  asStringList,
  isValidSnowflake,
  makeFieldSetter,
  type ModuleConfigFormProps,
} from "./helpers";
import { StringListEditor, ToggleRow } from "./shared";

export function SayModuleForm({ config, onChange }: ModuleConfigFormProps) {
  const setField = makeFieldSetter<SayConfig>(config, onChange);
  const quickMessages = asStringList(config.quick_messages);

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-3.5 text-xs text-[#b5bac1]">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#5865f2]" />
        <span>
          <code className="rounded bg-[#1e1f22] px-1 py-0.5 text-indigo-300">
            /say
          </code>{" "}
          與{" "}
          <code className="rounded bg-[#1e1f22] px-1 py-0.5 text-indigo-300">
            /schedule
          </code>{" "}
          指令僅限全域開發者使用；此處可自訂本伺服器的快速訊息選項。
        </span>
      </div>
      <StringListEditor
        label="快速訊息選項"
        values={quickMessages}
        onChange={(next) => setField("quick_messages", next)}
        maxItems={50}
        maxLength={100}
        addLabel="新增選項"
        placeholder="輸入預設訊息（最多 100 字元）"
        emptyText="尚未設定快速訊息選項，點選上方「新增選項」即可建立。"
        deleteAriaPrefix="刪除快速訊息選項"
      />
    </div>
  );
}

export function VoiceModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<VoiceConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <ToggleRow
        label="限制僅於機器人遊樂場頻道使用"
        description="開啟後，一般成員僅能在核心設定的「機器人遊樂場頻道」或下方允許的頻道使用語音預約踢出指令。"
        checked={asBool(config.restrict_to_playground, false)}
        onChange={(v) => setField("restrict_to_playground", v)}
      />
      <ChannelMultiSelect
        label="額外允許的文字頻道"
        textChannels={resources.text_channels}
        values={asSnowflakeList(config.allowed_channel_ids)}
        onChange={(v) => setField("allowed_channel_ids", v)}
      />
    </div>
  );
}

export function TraceLinkWarningModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<TraceLinkWarningConfig>(config, onChange);
  const fixTweetBotId = asSnowflake(config.fix_tweet_bot_id) ?? "";
  const invalidFixTweetId =
    Boolean(fixTweetBotId) && !isValidSnowflake(fixTweetBotId);

  return (
    <div className="space-y-4">
      <ToggleRow
        label="偵測 Instagram 追蹤連結"
        description="自動警告含有 igsh 等追蹤參數的 Instagram 連結。"
        checked={asBool(config.warn_instagram, true)}
        onChange={(v) => setField("warn_instagram", v)}
      />
      <ToggleRow
        label="偵測 Facebook 追蹤連結"
        description="自動警告含有分享追蹤參數的 Facebook 連結。"
        checked={asBool(config.warn_facebook, true)}
        onChange={(v) => setField("warn_facebook", v)}
      />
      <div>
        <label className={LABEL_CLASS}>FixTweet 機器人使用者 ID（選填）</label>
        <input
          type="text"
          value={fixTweetBotId}
          onChange={(e) => {
            const raw = e.target.value.trim();
            setField("fix_tweet_bot_id", raw ? raw : null);
          }}
          placeholder="1164651057243238400"
          className={`${INPUT_CLASS} font-mono${invalidFixTweetId ? " border-[#da373c]" : ""}`}
        />
        {invalidFixTweetId && (
          <p className="mt-1 text-xs text-[#f27474]">
            無效的 Discord 使用者 ID（須為正整數）。
          </p>
        )}
      </div>
      <ChannelMultiSelect
        label="忽略的文字頻道"
        textChannels={resources.text_channels}
        values={asSnowflakeList(config.ignored_channel_ids)}
        onChange={(v) => setField("ignored_channel_ids", v)}
      />
    </div>
  );
}
