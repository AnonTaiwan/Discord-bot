import { Lock, Settings2 } from "lucide-react";
import {
  MODULE_CATEGORY_LABELS,
  type ModuleCategory,
  type ModuleStatusDTO,
} from "../types/api";

interface ModuleCardProps {
  module: ModuleStatusDTO;
  busy?: boolean;
  canEdit?: boolean;
  onToggle: (module: ModuleStatusDTO, nextEnabled: boolean) => void;
  onConfigure: (module: ModuleStatusDTO) => void;
}

const CATEGORY_BADGE_STYLES: Record<ModuleCategory, string> = {
  core: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
  scheduled: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
  interactive: "bg-fuchsia-500/15 text-fuchsia-300 ring-fuchsia-500/30",
  admin: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
  optional: "bg-indigo-500/15 text-indigo-300 ring-indigo-500/30",
  system: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
};

export function ModuleCard({
  module,
  busy = false,
  canEdit = true,
  onToggle,
  onConfigure,
}: ModuleCardProps) {
  const categoryLabel =
    MODULE_CATEGORY_LABELS[module.category] ?? module.category;
  const badgeStyle =
    CATEGORY_BADGE_STYLES[module.category] ??
    "bg-[#3f4147]/40 text-[#dbdee1] ring-[#3f4147]";

  return (
    <div
      className={`flex flex-col justify-between rounded-xl border p-4 transition ${
        module.enabled
          ? "border-[#5865f2]/40 bg-[#2b2d31]"
          : "border-[#3f4147] bg-[#2b2d31]/70"
      }`}
    >
      <div>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="truncate text-base font-semibold text-[#f2f3f5]">
                {module.display_name}
              </h3>
              <span
                className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${badgeStyle}`}
              >
                {categoryLabel}
              </span>
              {module.is_global_dev_only && (
                <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300 ring-1 ring-rose-500/30">
                  <Lock className="h-3 w-3" />
                  開發者限定
                </span>
              )}
            </div>
            <p className="mt-1 font-mono text-[11px] text-[#949ba4]">
              {module.module_key}
            </p>
          </div>

          <button
            type="button"
            role="switch"
            aria-checked={module.enabled}
            aria-label={`${module.enabled ? "停用" : "啟用"} ${module.display_name}`}
            disabled={busy || !canEdit}
            onClick={() => onToggle(module, !module.enabled)}
            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition focus:outline-none focus:ring-2 focus:ring-[#5865f2]/50 ${
              busy || !canEdit ? "cursor-not-allowed opacity-50" : "cursor-pointer"
            } ${module.enabled ? "bg-[#23a55a]" : "bg-[#4e5058]"}`}
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                module.enabled ? "translate-x-6" : "translate-x-1"
              }`}
            />
          </button>
        </div>

        <p className="mt-3 text-sm leading-relaxed text-[#b5bac1]">
          {module.description}
        </p>
      </div>

      <div className="mt-4 flex items-center justify-between border-t border-[#3f4147]/70 pt-3">
        <span
          className={`inline-flex items-center gap-1.5 text-xs font-medium ${
            module.enabled ? "text-emerald-400" : "text-[#949ba4]"
          }`}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              module.enabled ? "bg-emerald-400" : "bg-[#6d6f78]"
            }`}
          />
          {module.enabled ? "已啟用" : "已停用"}
        </span>

        <button
          type="button"
          disabled={!canEdit}
          onClick={() => onConfigure(module)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#35373c] px-3 py-1.5 text-xs font-medium text-[#f2f3f5] transition hover:bg-[#404249] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Settings2 className="h-3.5 w-3.5" />
          設定模組
        </button>
      </div>
    </div>
  );
}
