import { Link } from "react-router-dom";
import { ExternalLink, Info, Lock } from "lucide-react";
import { ChannelMultiSelect, ChannelSelect } from "../ChannelSelect";
import { RoleMultiSelect, RoleSelect } from "../RoleMultiSelect";
import type {
  AdminRemindConfig,
  CommendConfig,
  EnrichConfig,
  HaltConfig,
  LogConfig,
  ManageConfig,
  MemberConfig,
  RecordConfig,
} from "../../types/api";
import {
  INPUT_CLASS,
  LABEL_CLASS,
  asBool,
  asNum,
  asSnowflake,
  asSnowflakeList,
  asStr,
  makeFieldSetter,
  type ModuleConfigFormProps,
} from "./helpers";
import { NumberInput, ToggleRow } from "./shared";

export function CommendModuleForm({ config, onChange }: ModuleConfigFormProps) {
  const setField = makeFieldSetter<CommendConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <ToggleRow
        label="達到門檻時自動禁言"
        description="當成員累計表揚次數達到門檻時，自動施予指定秒數的禁言。"
        checked={asBool(config.enable_auto_timeout, true)}
        onChange={(v) => setField("enable_auto_timeout", v)}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className={LABEL_CLASS}>禁言門檻次數（1–100）</label>
          <NumberInput
            min={1}
            max={100}
            step={1}
            value={asNum(config.timeout_threshold, 3)}
            fallback={3}
            ariaLabel="禁言門檻次數"
            onChange={(v) => setField("timeout_threshold", v)}
          />
        </div>
        <div>
          <label className={LABEL_CLASS}>禁言秒數（5–2419200）</label>
          <NumberInput
            min={5}
            max={2419200}
            step={1}
            value={asNum(config.timeout_seconds, 60)}
            fallback={60}
            ariaLabel="禁言秒數"
            onChange={(v) => setField("timeout_seconds", v)}
          />
        </div>
      </div>
    </div>
  );
}

export function AdminRemindModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<AdminRemindConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <ChannelSelect
        label="監聽的管理頻道"
        textChannels={resources.text_channels}
        value={asSnowflake(config.channel_id)}
        onChange={(v) => setField("channel_id", v)}
        helperText="留空時將改用核心設定的「管理頻道」。"
      />
      <div>
        <label className={LABEL_CLASS}>提醒冷卻時間（分鐘，1–1440）</label>
        <NumberInput
          min={1}
          max={1440}
          step={1}
          value={asNum(config.cooldown_minutes, 5)}
          fallback={5}
          ariaLabel="提醒冷卻時間"
          onChange={(v) => setField("cooldown_minutes", v)}
        />
      </div>
    </div>
  );
}

export function ManageModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<ManageConfig>(config, onChange);

  return (
    <ChannelSelect
      label="頻道刪除備份紀錄頻道"
      textChannels={resources.text_channels}
      value={asSnowflake(config.log_channel_id)}
      onChange={(v) => setField("log_channel_id", v)}
      helperText="留空時將改用核心設定的「頻道備份紀錄頻道」。"
    />
  );
}

export function LogModuleForm({
  config,
  resources,
  isDeveloper,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<LogConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <ToggleRow
        label="記錄斜線指令使用歷史"
        description="開啟後將記錄本伺服器的斜線指令執行紀錄，可於「紀錄、排程與抽籤池」檢視。"
        checked={asBool(config.record_command_logs, true)}
        onChange={(v) => setField("record_command_logs", v)}
      />
      <ChannelSelect
        label="頻道對話備份輸出頻道"
        textChannels={resources.text_channels}
        value={asSnowflake(config.channel_log_channel_id)}
        onChange={(v) => setField("channel_log_channel_id", v)}
      />
      <div
        className="space-y-3 rounded-lg border border-amber-500/30 bg-amber-500/5 p-4"
        title={!isDeveloper ? "此授權清單僅限全域開發者修改。" : undefined}
      >
        <div className="flex items-start gap-2 text-xs text-amber-200">
          <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>
            <code className="rounded bg-[#1e1f22] px-1 py-0.5 text-amber-100">
              /restart
            </code>{" "}
            預設僅限全域開發者使用；僅全域開發者可在此授權本伺服器特定身分組執行重啟指令（
            <code className="rounded bg-[#1e1f22] px-1 py-0.5 text-amber-100">
              /log
            </code>{" "}
            與{" "}
            <code className="rounded bg-[#1e1f22] px-1 py-0.5 text-amber-100">
              /command-history
            </code>{" "}
            一律僅限全域開發者使用）。
          </span>
        </div>
        <RoleMultiSelect
          label="授權執行 /restart 指令的身分組"
          roles={resources.roles}
          values={asSnowflakeList(config.allowed_role_ids)}
          disabled={!isDeveloper}
          onChange={(v) => setField("allowed_role_ids", v)}
          placeholder="選擇授權身分組（預設僅限全域開發者）..."
        />
      </div>
    </div>
  );
}

export function MemberModuleForm({
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<MemberConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <ToggleRow
        label="自動偵測缺少指定身分組的成員"
        description="每分鐘檢查一次伺服器成員並自動標記缺少指定身分組者。"
        checked={asBool(config.auto_detect, false)}
        onChange={(v) => setField("auto_detect", v)}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <RoleSelect
          label="必要身分組"
          roles={resources.roles}
          value={asSnowflake(config.required_role_id)}
          onChange={(v) => setField("required_role_id", v)}
        />
        <RoleSelect
          label="缺少身分組時給予的標記身分組"
          roles={resources.roles}
          value={asSnowflake(config.missing_role_id)}
          onChange={(v) => setField("missing_role_id", v)}
        />
        <RoleSelect
          label="通知身分組"
          roles={resources.roles}
          value={asSnowflake(config.notify_role_id)}
          onChange={(v) => setField("notify_role_id", v)}
        />
        <RoleSelect
          label="機器人身分組（排除檢查）"
          roles={resources.roles}
          value={asSnowflake(config.bot_role_id)}
          onChange={(v) => setField("bot_role_id", v)}
        />
      </div>
    </div>
  );
}

export function EnrichModuleForm({
  guildId,
  config,
  resources,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<EnrichConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between rounded-lg border border-[#5865f2]/40 bg-[#5865f2]/10 px-4 py-3 text-sm">
        <span className="text-indigo-100">
          分身頭像、名稱與自訂語錄請前往專屬管理頁面設定。
        </span>
        <Link
          to={`/guilds/${guildId}/enrich`}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex shrink-0 items-center gap-1 font-medium text-indigo-300 hover:text-white"
        >
          前往管理
          <ExternalLink className="h-3.5 w-3.5" />
        </Link>
      </div>
      <ChannelMultiSelect
        label="允許觸發分身語錄的頻道"
        textChannels={resources.text_channels}
        values={asSnowflakeList(config.allowed_channel_ids)}
        onChange={(v) => setField("allowed_channel_ids", v)}
      />
      <ChannelSelect
        label="成員上線提醒發送頻道"
        textChannels={resources.text_channels}
        value={asSnowflake(config.online_remind_channel_id)}
        onChange={(v) => setField("online_remind_channel_id", v)}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className={LABEL_CLASS}>語錄觸發機率（0–1）</label>
          <NumberInput
            min={0}
            max={1}
            step="any"
            value={asNum(config.trigger_probability, 0.25)}
            fallback={0.25}
            ariaLabel="語錄觸發機率"
            onChange={(v) => setField("trigger_probability", v)}
          />
        </div>
        <div>
          <label className={LABEL_CLASS}>上線提醒觸發機率（0–1）</label>
          <NumberInput
            min={0}
            max={1}
            step="any"
            value={asNum(config.online_remind_probability, 0.25)}
            fallback={0.25}
            ariaLabel="上線提醒觸發機率"
            onChange={(v) => setField("online_remind_probability", v)}
          />
        </div>
      </div>
    </div>
  );
}

export function RecordModuleForm({
  config,
  resources,
  isDeveloper,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<RecordConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <ChannelSelect
        label="錄音結果輸出頻道"
        textChannels={resources.text_channels}
        value={asSnowflake(config.output_channel_id)}
        onChange={(v) => setField("output_channel_id", v)}
        helperText="留空時將改用核心設定的「工作人員頻道」。"
      />
      <div>
        <label className={LABEL_CLASS}>自動分段重啟間隔（分鐘，5–360）</label>
        <NumberInput
          min={5}
          max={360}
          step={1}
          value={asNum(config.auto_restart_minutes, 60)}
          fallback={60}
          ariaLabel="自動分段重啟間隔"
          onChange={(v) => setField("auto_restart_minutes", v)}
        />
      </div>

      <div
        className="space-y-3 rounded-lg border border-amber-500/30 bg-amber-500/5 p-4"
        title={
          !isDeveloper
            ? "此選項共用機器人擁有者的 Google 雲端硬碟憑證，僅限全域開發者修改。"
            : undefined
        }
      >
        <div className="flex items-start gap-2 text-xs text-amber-200">
          <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>
            Google 雲端硬碟上傳設定共用機器人擁有者憑證，僅限全域開發者啟用與修改。未啟用時，錄音檔將以 Discord 附件方式直接上傳。
          </span>
        </div>
        <ToggleRow
          label="啟用 Google 雲端硬碟自動上傳"
          badge="僅限全域開發者"
          checked={asBool(config.drive_upload_enabled, false)}
          disabled={!isDeveloper}
          onChange={(v) => setField("drive_upload_enabled", v)}
        />
        <div>
          <label className={LABEL_CLASS}>Google 雲端硬碟資料夾 ID</label>
          <input
            type="text"
            maxLength={256}
            disabled={!isDeveloper}
            value={asStr(config.google_drive_folder_id, "")}
            onChange={(e) =>
              setField("google_drive_folder_id", e.target.value.trim() || null)
            }
            placeholder="例如：1AbCdEfGhIjKlMnOpQrStUvWxYz"
            className={`${INPUT_CLASS} font-mono`}
          />
        </div>
      </div>
    </div>
  );
}

export function HaltModuleForm({
  config,
  resources,
  isDeveloper,
  onChange,
}: ModuleConfigFormProps) {
  const setField = makeFieldSetter<HaltConfig>(config, onChange);

  return (
    <div className="space-y-4">
      <div className="space-y-3 rounded-lg border border-amber-500/30 bg-amber-500/5 p-4">
        <div className="flex items-start gap-2 text-xs text-amber-200">
          <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>
            <code className="rounded bg-[#1e1f22] px-1 py-0.5 text-amber-100">
              /halt
            </code>{" "}
            緊急停機指令預設僅限全域開發者使用；全域開發者可在此授權本伺服器特定身分組執行緊急停機。
          </span>
        </div>
        <RoleMultiSelect
          label="授權執行 /halt 指令的身分組"
          roles={resources.roles}
          values={asSnowflakeList(config.allowed_role_ids)}
          disabled={!isDeveloper}
          onChange={(v) => setField("allowed_role_ids", v)}
          placeholder="選擇授權身分組（預設僅限全域開發者）..."
        />
      </div>
    </div>
  );
}

export function CogUpdateModuleForm() {
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-4 text-sm text-[#b5bac1]">
      <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#5865f2]" />
      <span>
        <code className="rounded bg-[#1e1f22] px-1.5 py-0.5 text-xs text-indigo-300">
          !Cog_Update
        </code>{" "}
        文字指令已停用淘汰；請改用 Git 部署更新，或前往「開發者控制面板」重新載入 Cog 模組。
      </span>
    </div>
  );
}

export function NoConfigModuleForm() {
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-[#3f4147] bg-[#232428] p-4 text-sm text-[#b5bac1]">
      <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#949ba4]" />
      <span>此模組無須額外細部設定，只需透過開關控制啟用或停用即可。</span>
    </div>
  );
}
