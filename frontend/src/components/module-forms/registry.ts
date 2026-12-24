import type { ComponentType } from "react";
import type { ModuleKey } from "../../types/api";
import {
  AdminRemindModuleForm,
  CogUpdateModuleForm,
  CommendModuleForm,
  EnrichModuleForm,
  HaltModuleForm,
  LogModuleForm,
  ManageModuleForm,
  MemberModuleForm,
  NoConfigModuleForm,
  RecordModuleForm,
} from "./AdminForms";
import { AutoReplyEditor } from "./AutoReplyEditor";
import {
  SayModuleForm,
  TraceLinkWarningModuleForm,
  VoiceModuleForm,
} from "./CoreForms";
import {
  FunPunishModuleForm,
  GachaModuleForm,
  LottoModuleForm,
  OmikujiModuleForm,
} from "./InteractiveForms";
import {
  HealthModuleForm,
  RoutineManageModuleForm,
  RoutineMessageModuleForm,
} from "./ScheduledForms";
import type { ModuleConfigFormProps } from "./helpers";

export const MODULE_FORM_REGISTRY: Record<
  ModuleKey,
  ComponentType<ModuleConfigFormProps>
> = {
  say: SayModuleForm,
  voice: VoiceModuleForm,
  trace_link_warning: TraceLinkWarningModuleForm,
  health: HealthModuleForm,
  routine_manage: RoutineManageModuleForm,
  routine_message: RoutineMessageModuleForm,
  fun_punish: FunPunishModuleForm,
  gacha: GachaModuleForm,
  lotto: LottoModuleForm,
  omikuji: OmikujiModuleForm,
  commend: CommendModuleForm,
  admin_remind: AdminRemindModuleForm,
  manage: ManageModuleForm,
  log: LogModuleForm,
  member: MemberModuleForm,
  auto_reply: AutoReplyEditor,
  enrich: EnrichModuleForm,
  record: RecordModuleForm,
  custom: NoConfigModuleForm,
  halt: HaltModuleForm,
  cogupdate: CogUpdateModuleForm,
  environment: NoConfigModuleForm,
};
