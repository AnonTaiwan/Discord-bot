/**
 * TypeScript contract mirroring backend module & API schemas.
 * All Discord snowflake IDs are strictly typed as `string` to prevent
 * JavaScript Number.MAX_SAFE_INTEGER precision loss on 64-bit snowflakes.
 */

export type Snowflake = string;
export type OptionalSnowflake = Snowflake | null;

export const MAX_HEALTH_ENDPOINTS = 10;
export const MAX_ENRICH_PERSONAS = 20;
export const MAX_ENRICH_PROFILES_PER_GUILD = 100;
export const MAX_ENRICH_AVATAR_B64_LEN = 512 * 1024; // 512 KB base64 payload cap
export const MAX_AUTO_REPLY_TRIGGER_LEN = 200;
export const MAX_AUTO_REPLY_TRIGGERS = 50;

export type ModuleCategory =
  | "core"
  | "scheduled"
  | "interactive"
  | "admin"
  | "optional"
  | "system";

export const MODULE_CATEGORY_LABELS: Record<ModuleCategory, string> = {
  core: "核心工具",
  scheduled: "排程任務",
  interactive: "互動娛樂",
  admin: "管理紀錄",
  optional: "進階選用",
  system: "開發者系統",
};

export const MODULE_CATEGORY_ORDER: ModuleCategory[] = [
  "core",
  "scheduled",
  "interactive",
  "admin",
  "optional",
  "system",
];

// ---------------------------------------------------------------------------
// Per-Module Config Schemas
// ---------------------------------------------------------------------------

export interface SayConfig {
  quick_messages: string[];
}

export interface VoiceConfig {
  restrict_to_playground: boolean;
  allowed_channel_ids: Snowflake[];
}

export interface TraceLinkWarningConfig {
  warn_instagram: boolean;
  warn_facebook: boolean;
  fix_tweet_bot_id: OptionalSnowflake;
  ignored_channel_ids: Snowflake[];
}

export interface HealthConfig {
  channel_id: OptionalSnowflake;
  endpoints: string[];
  schedule_hours: number[];
}

export interface CountdownItem {
  channel_id: Snowflake;
  target_date: string; // YYYY-MM-DD
  template: string;
}

export interface RoutineManageConfig {
  countdowns: CountdownItem[];
}

export type RoutineKind = "daily" | "countdown" | "anniversary" | "one_time";

export interface CustomRoutineItem {
  id: string;
  name: string;
  channel_id: Snowflake;
  hours: number[];
  message: string;
  target_date: string | null;
  event_days?: number;
  mention_user_ids: Snowflake[];
  kind: RoutineKind;
}

export interface RoutineMessageConfig {
  greeting_enabled: boolean;
  greeting_channel_id: OptionalSnowflake;
  greeting_hour: number;
  custom_routines: CustomRoutineItem[];
}

export interface FunPunishConfig {
  rate_limit_count: number;
  rate_limit_window_sec: number;
}

export interface GachaConfig {
  restrict_to_playground: boolean;
  allowed_channel_ids: Snowflake[];
  emoji_n: string;
  emoji_r: string;
  emoji_sr: string;
  normal_rates: [number, number, number];
  fes_rates: [number, number, number];
}

export interface LottoConfig {
  admin_only_manage: boolean;
  rate_limit_sec: number;
}

type OmikujiResult =
  | "Daikichi"
  | "Chukichi"
  | "Shokichi"
  | "Kichi"
  | "Suekichi"
  | "Kyo"
  | "Daikyo";

export interface OmikujiSpecialEvent {
  month: number;
  day: number;
  message: string;
  pic_filename: string | null;
  forced_result?: OmikujiResult | null;
  user_ids: Snowflake[];
}

export interface OmikujiConfig {
  restrict_to_playground: boolean;
  allowed_channel_ids: Snowflake[];
  daily_reset_channel_id: OptionalSnowflake;
  daikyo_commend_enabled: boolean;
  special_events: OmikujiSpecialEvent[];
}

export interface CommendConfig {
  timeout_threshold: number;
  timeout_seconds: number;
  enable_auto_timeout: boolean;
}

export interface AdminRemindConfig {
  channel_id: OptionalSnowflake;
  cooldown_minutes: number;
}

export interface ManageConfig {
  log_channel_id: OptionalSnowflake;
}

export interface LogConfig {
  record_command_logs: boolean;
  channel_log_channel_id: OptionalSnowflake;
  allowed_role_ids: Snowflake[];
}

export interface MemberConfig {
  auto_detect: boolean;
  required_role_id: OptionalSnowflake;
  missing_role_id: OptionalSnowflake;
  notify_role_id: OptionalSnowflake;
  bot_role_id: OptionalSnowflake;
}

export interface AutoReplyRule {
  reply: string;
  probability: number;
  triggers: string[];
}

export interface AutoReplyStickerRule {
  sticker_id: Snowflake;
  probability: number;
  triggers: string[];
}

export interface AutoReplySpecialCareRule {
  user_id: Snowflake;
  reply: string;
  is_media: boolean;
  probability: number;
}

export interface AutoReplyWebhookRule {
  webhook_user_id: Snowflake;
  channel_id: Snowflake;
  reply: string;
  probability: number;
  ignore_user_ids: Snowflake[];
}

export interface AutoReplyConfig {
  ignored_channel_ids: Snowflake[];
  replies: AutoReplyRule[];
  tagged_replies: AutoReplyRule[];
  sticker_replies: AutoReplyStickerRule[];
  special_care: AutoReplySpecialCareRule[];
  webhook_replies: AutoReplyWebhookRule[];
}

export interface EnrichConfig {
  allowed_channel_ids: Snowflake[];
  online_remind_channel_id: OptionalSnowflake;
  trigger_probability: number;
  online_remind_probability: number;
}

export interface RecordConfig {
  output_channel_id: OptionalSnowflake;
  drive_upload_enabled: boolean;
  google_drive_folder_id: string | null;
  auto_restart_minutes: number;
}

type EmptyModuleConfig = Record<string, never>;

export interface HaltConfig {
  allowed_role_ids: Snowflake[];
}

interface ModuleConfigMap {
  say: SayConfig;
  voice: VoiceConfig;
  trace_link_warning: TraceLinkWarningConfig;
  health: HealthConfig;
  routine_manage: RoutineManageConfig;
  routine_message: RoutineMessageConfig;
  fun_punish: FunPunishConfig;
  gacha: GachaConfig;
  lotto: LottoConfig;
  omikuji: OmikujiConfig;
  commend: CommendConfig;
  admin_remind: AdminRemindConfig;
  manage: ManageConfig;
  log: LogConfig;
  member: MemberConfig;
  auto_reply: AutoReplyConfig;
  enrich: EnrichConfig;
  record: RecordConfig;
  custom: EmptyModuleConfig;
  halt: HaltConfig;
  cogupdate: EmptyModuleConfig;
  environment: EmptyModuleConfig;
}

export type ModuleKey = keyof ModuleConfigMap;
export type ModuleConfig = ModuleConfigMap[ModuleKey];

// ---------------------------------------------------------------------------
// FastAPI Request & Response DTOs
// ---------------------------------------------------------------------------

export interface AuthMeResponse {
  user_id: Snowflake;
  username: string;
  global_name: string | null;
  avatar_url: string | null;
  bot_name?: string | null;
  bot_avatar_url?: string | null;
  is_developer: boolean;
  invite_url: string | null;
}

export interface BotPublicInfoResponse {
  ok: boolean;
  bot_name?: string | null;
  bot_avatar_url?: string | null;
}

export interface GuildSummary {
  guild_id: Snowflake;
  name: string;
  icon_url: string | null;
  bot_present: boolean;
  member_count: number | null;
  enabled_module_count: number;
  is_developer_view: boolean;
}

export interface GuildListResponse {
  guilds: GuildSummary[];
}

export interface GuildCoreConfigDTO {
  guild_id: Snowflake;
  timezone: string;
  bot_playground_channel_id: OptionalSnowflake;
  admin_channel_id: OptionalSnowflake;
  channel_log_channel_id: OptionalSnowflake;
  worker_channel_id: OptionalSnowflake;
  offtopic_channel_id: OptionalSnowflake;
  test_channel_id: OptionalSnowflake;
  tts_channel_id: OptionalSnowflake;
  operator_role_ids: Snowflake[];
  worker_role_ids: Snowflake[];
  updated_at: string | null;
  updated_by: OptionalSnowflake;
}

export interface GuildCoreConfigUpdateRequest {
  timezone: string;
  bot_playground_channel_id: OptionalSnowflake;
  admin_channel_id: OptionalSnowflake;
  channel_log_channel_id: OptionalSnowflake;
  worker_channel_id: OptionalSnowflake;
  offtopic_channel_id: OptionalSnowflake;
  test_channel_id: OptionalSnowflake;
  tts_channel_id: OptionalSnowflake;
  operator_role_ids: Snowflake[];
  worker_role_ids: Snowflake[];
}

export interface ModuleStatusDTO {
  module_key: ModuleKey;
  display_name: string;
  description: string;
  category: ModuleCategory;
  is_global_dev_only: boolean;
  enabled: boolean;
  config: Record<string, unknown>;
  updated_at: string | null;
  updated_by: OptionalSnowflake;
}

export interface ModuleUpdateRequest {
  enabled: boolean;
  config: Record<string, unknown>;
}

export interface BulkModuleToggleRequest {
  enabled: boolean;
  module_keys?: ModuleKey[];
}

export interface BulkModuleToggleResponse {
  updated_keys: ModuleKey[];
  skipped_keys: ModuleKey[];
  modules: ModuleStatusDTO[];
}

export interface GuildOverviewResponse {
  guild_id: Snowflake;
  name: string;
  icon_url: string | null;
  bot_present: boolean;
  member_count: number | null;
  enabled_module_count: number;
  total_module_count: number;
  core_config: GuildCoreConfigDTO;
  modules: ModuleStatusDTO[];
}

export interface DiscordChannelDTO {
  id: Snowflake;
  name: string;
  category: string | null;
  position: number;
}

export interface DiscordRoleDTO {
  id: Snowflake;
  name: string;
  color: string;
  position: number;
  managed: boolean;
}

interface DiscordEmojiDTO {
  id: Snowflake;
  name: string;
  animated: boolean;
  url: string;
}

interface DiscordStickerDTO {
  id: Snowflake;
  name: string;
  url: string;
}

export interface GuildResourcesResponse {
  text_channels: DiscordChannelDTO[];
  voice_channels: DiscordChannelDTO[];
  roles: DiscordRoleDTO[];
  emojis: DiscordEmojiDTO[];
  stickers: DiscordStickerDTO[];
  static_files: string[];
  omikuji_files: string[];
}

export interface EnrichPersonaDTO {
  id?: number | null;
  name: string;
  avatar_b64: string | null;
  custom_messages: string[];
}

export interface DiscordUserDTO {
  id: Snowflake;
  username: string | null;
  display_name: string | null;
  avatar_url: string | null;
  in_guild: boolean;
}

export interface EnrichProfileDTO {
  id: number;
  guild_id: Snowflake;
  user_id: Snowflake;
  user?: DiscordUserDTO | null;
  gender: string;
  status: boolean;
  online_remind: boolean;
  personas: EnrichPersonaDTO[];
}

export interface EnrichProfileCreateRequest {
  user_id: Snowflake;
  gender: string;
  status: boolean;
  online_remind: boolean;
  personas: EnrichPersonaDTO[];
}

export interface EnrichProfileUpdateRequest {
  gender?: string | null;
  status?: boolean | null;
  online_remind?: boolean | null;
  personas?: EnrichPersonaDTO[] | null;
}

export interface EnrichProfileListResponse {
  profiles: EnrichProfileDTO[];
}

export interface LottoPoolResponse {
  user_ids: Snowflake[];
  users?: DiscordUserDTO[];
}

export interface LottoAddUserRequest {
  user_id: Snowflake;
}

export interface ScheduledMessageDTO {
  id: number;
  guild_id: Snowflake;
  channel_id: Snowflake;
  message: string;
  scheduled_at: string;
}

export interface ScheduledMessageCreateRequest {
  channel_id: Snowflake;
  message: string;
  scheduled_at: string;
}

export interface ScheduledMessageListResponse {
  items: ScheduledMessageDTO[];
}

export interface CommandLogDTO {
  id: number;
  guild_id: OptionalSnowflake;
  time: string;
  user_name: string;
  user_id: OptionalSnowflake;
  command_content: string;
}

export interface CommandLogListResponse {
  items: CommandLogDTO[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminStatusResponse {
  bot_ready: boolean;
  latency_ms: number | null;
  uptime_seconds: number;
  guild_count: number;
  loaded_cogs: string[];
  active_recordings: Snowflake[];
}

export interface AdminActionResponse {
  ok: boolean;
  message: string;
}

export interface AdminCogItem {
  name: string;
  loaded: boolean;
}

export interface AdminCogsResponse {
  cogs: AdminCogItem[];
}
