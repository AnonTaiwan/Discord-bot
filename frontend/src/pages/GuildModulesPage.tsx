import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Power, PowerOff, Save, Search } from "lucide-react";
import { api, ApiError } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { Modal } from "../components/Modal";
import { ModuleCard } from "../components/ModuleCard";
import { ModuleConfigForm } from "../components/ModuleConfigForm";
import {
  hydrateConfigKeys,
  stripConfigKeys,
  validateModuleConfig,
} from "../components/module-forms/helpers";
import { FormValidationContext } from "../components/module-forms/validationContext";
import { useAuth } from "../context/useAuth";
import { useGuild } from "../context/useGuild";
import { useToast } from "../context/useToast";
import {
  MODULE_CATEGORY_LABELS,
  MODULE_CATEGORY_ORDER,
  type ModuleStatusDTO,
} from "../types/api";

export function GuildModulesPage() {
  const {
    guildId,
    overview,
    resources,
    loading,
    errorMsg,
    updateModules,
    updateSingleModule,
  } = useGuild();
  const { user } = useAuth();
  const toast = useToast();

  const modules = useMemo(() => overview?.modules ?? [], [overview?.modules]);

  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [busyKeys, setBusyKeys] = useState<Set<string>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [confirmBulkAction, setConfirmBulkAction] = useState<
    "enable" | "disable" | null
  >(null);

  // Editor modal state
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [draftEnabled, setDraftEnabled] = useState(false);
  const [draftConfig, setDraftConfig] = useState<Record<string, unknown>>({});
  const [savingDraft, setSavingDraft] = useState(false);
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false);
  const [fieldErrorCount, setFieldErrorCount] = useState(0);

  const isMountedRef = useRef(true);
  const sessionGenRef = useRef(0);
  const toggleLocksRef = useRef<Set<string>>(new Set());
  const saveLockRef = useRef(false);
  const bulkLockRef = useRef(false);
  const fieldErrorsRef = useRef<Map<string, string>>(new Map());

  useEffect(() => {
    isMountedRef.current = true;
    sessionGenRef.current += 1;
    return () => {
      isMountedRef.current = false;
      sessionGenRef.current += 1;
    };
  }, [guildId]);

  const validationContextValue = useMemo(
    () => ({
      setFieldError: (fieldId: string, errorMessage: string | null) => {
        const prevSize = fieldErrorsRef.current.size;
        if (errorMessage) {
          fieldErrorsRef.current.set(fieldId, errorMessage);
        } else {
          fieldErrorsRef.current.delete(fieldId);
        }
        const nextSize = fieldErrorsRef.current.size;
        if (nextSize !== prevSize && isMountedRef.current) {
          setFieldErrorCount(nextSize);
        }
      },
    }),
    [],
  );

  const visibleModules = useMemo(
    () => modules.filter((m) => !m.is_global_dev_only || user?.is_developer),
    [modules, user?.is_developer],
  );

  const categories = useMemo(() => {
    const present = new Set(visibleModules.map((m) => m.category));
    return MODULE_CATEGORY_ORDER.filter((cat) => present.has(cat));
  }, [visibleModules]);

  const filteredModules = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return visibleModules.filter((m) => {
      if (selectedCategory !== "all" && m.category !== selectedCategory) {
        return false;
      }
      if (!q) return true;
      return (
        m.display_name.toLowerCase().includes(q) ||
        m.description.toLowerCase().includes(q) ||
        m.module_key.toLowerCase().includes(q)
      );
    });
  }, [visibleModules, selectedCategory, searchQuery]);

  const editingModule = useMemo(
    () => modules.find((m) => m.module_key === editingKey) ?? null,
    [modules, editingKey],
  );

  const hasFieldErrors = fieldErrorCount > 0;

  const isModalDirty = useMemo(() => {
    if (!editingModule) return false;
    return (
      hasFieldErrors ||
      draftEnabled !== editingModule.enabled ||
      JSON.stringify(stripConfigKeys(draftConfig)) !==
        JSON.stringify(editingModule.config ?? {})
    );
  }, [editingModule, hasFieldErrors, draftEnabled, draftConfig]);

  const openEditor = (mod: ModuleStatusDTO) => {
    if (
      bulkLockRef.current ||
      (guildId !== undefined &&
        toggleLocksRef.current.has(`${guildId}:${mod.module_key}`)) ||
      busyKeys.has(mod.module_key)
    )
      return;
    fieldErrorsRef.current.clear();
    setFieldErrorCount(0);
    setEditingKey(mod.module_key);
    setDraftEnabled(mod.enabled);
    setDraftConfig(hydrateConfigKeys(mod.config ?? {}));
    setConfirmDiscardOpen(false);
  };

  const requestCloseEditor = useCallback(() => {
    if (savingDraft) return;
    if (isModalDirty) {
      setConfirmDiscardOpen(true);
      return;
    }
    fieldErrorsRef.current.clear();
    setFieldErrorCount(0);
    setEditingKey(null);
  }, [savingDraft, isModalDirty]);

  const handleToggle = async (mod: ModuleStatusDTO, nextEnabled: boolean) => {
    if (!guildId || bulkLockRef.current) return;
    const lockKey = `${guildId}:${mod.module_key}`;
    if (toggleLocksRef.current.has(lockKey)) return;
    const gen = sessionGenRef.current;
    toggleLocksRef.current.add(lockKey);
    setBusyKeys((prev) => new Set(prev).add(mod.module_key));

    try {
      const updated = await api.updateGuildModule(guildId, mod.module_key, {
        enabled: nextEnabled,
        config: mod.config,
      });
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      updateSingleModule(updated);
      toast.success(
        `已${updated.enabled ? "啟用" : "停用"}「${updated.display_name}」模組。`,
      );
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError ? err.message : "更新模組開關失敗，請重試。",
      );
    } finally {
      toggleLocksRef.current.delete(lockKey);
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setBusyKeys((prev) => {
          const next = new Set(prev);
          next.delete(mod.module_key);
          return next;
        });
      }
    }
  };

  const handleBulkToggle = async (enabled: boolean) => {
    if (
      !guildId ||
      bulkLockRef.current ||
      toggleLocksRef.current.size > 0
    ) {
      return;
    }
    const gen = sessionGenRef.current;
    bulkLockRef.current = true;
    setBulkBusy(true);
    setConfirmBulkAction(null);

    try {
      const res = await api.bulkToggleGuildModules(guildId, { enabled });
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      updateModules(res.modules);
      const actionText = enabled ? "啟用" : "停用";
      if (res.skipped_keys.length > 0) {
        toast.info(
          `已${actionText} ${res.updated_keys.length} 項模組（略過 ${res.skipped_keys.length} 項尚未完成設定的模組）。`,
        );
      } else {
        toast.success(`已一次${actionText} ${res.updated_keys.length} 項模組。`);
      }
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError
          ? err.message
          : "批次更新模組狀態失敗，請重試。",
      );
    } finally {
      bulkLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setBulkBusy(false);
      }
    }
  };

  const handleSaveDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guildId || !editingModule || saveLockRef.current) return;

    if (fieldErrorsRef.current.size > 0) {
      const firstError = fieldErrorsRef.current.values().next().value;
      toast.error(
        firstError ?? "表單尚有格式錯誤的欄位，請修正紅框欄位後再儲存。",
      );
      return;
    }

    const cleanConfig = stripConfigKeys(draftConfig);
    const validationErr = validateModuleConfig(
      editingModule.module_key,
      cleanConfig,
    );
    if (validationErr) {
      toast.error(validationErr);
      return;
    }

    const gen = sessionGenRef.current;
    saveLockRef.current = true;
    setSavingDraft(true);

    try {
      const updated = await api.updateGuildModule(
        guildId,
        editingModule.module_key,
        {
          enabled: draftEnabled,
          config: cleanConfig,
        },
      );
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      updateSingleModule(updated);
      toast.success(`已儲存「${updated.display_name}」模組設定。`);
      fieldErrorsRef.current.clear();
      setFieldErrorCount(0);
      setEditingKey(null);
      setConfirmDiscardOpen(false);
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError
          ? err.message
          : "儲存模組設定失敗，請檢查欄位格式。",
      );
    } finally {
      saveLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setSavingDraft(false);
      }
    }
  };

  if (loading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 6 }).map((_, idx) => (
          <div
            key={idx}
            className="h-44 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]"
          />
        ))}
      </div>
    );
  }

  if (errorMsg || !resources) {
    return (
      <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-200">
        {errorMsg ?? "無法載入模組資料。"}
      </div>
    );
  }

  return (
    <>
      <div className="space-y-5">
        {/* Toolbar: Search + Bulk Actions (Row 1) & Category Tabs (Row 2) */}
        <div className="space-y-3">
          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative w-full sm:max-w-xs">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[#949ba4]" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="搜尋模組名稱或代碼..."
                className="w-full rounded-lg border border-[#3f4147] bg-[#2b2d31] py-2 pr-3 pl-9 text-sm text-[#f2f3f5] placeholder-[#949ba4] focus:border-[#5865f2] focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2 sm:justify-end">
              <button
                type="button"
                disabled={bulkBusy || busyKeys.size > 0}
                onClick={() => setConfirmBulkAction("enable")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600/20 px-3 py-2 text-xs font-medium text-emerald-300 ring-1 ring-emerald-500/30 transition hover:bg-emerald-600/30 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Power className="h-3.5 w-3.5" />
                全部啟用
              </button>
              <button
                type="button"
                disabled={bulkBusy || busyKeys.size > 0}
                onClick={() => setConfirmBulkAction("disable")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#2b2d31] px-3 py-2 text-xs font-medium text-[#dbdee1] ring-1 ring-[#3f4147] transition hover:bg-[#35373c] hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                <PowerOff className="h-3.5 w-3.5" />
                全部停用
              </button>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => setSelectedCategory("all")}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                selectedCategory === "all"
                  ? "bg-[#5865f2] text-white"
                  : "bg-[#2b2d31] text-[#b5bac1] hover:bg-[#35373c] hover:text-white"
              }`}
            >
              全部模組 ({visibleModules.length})
            </button>
            {categories.map((cat) => {
              const count = visibleModules.filter(
                (m) => m.category === cat,
              ).length;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setSelectedCategory(cat)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    selectedCategory === cat
                      ? "bg-[#5865f2] text-white"
                      : "bg-[#2b2d31] text-[#b5bac1] hover:bg-[#35373c] hover:text-white"
                  }`}
                >
                  {MODULE_CATEGORY_LABELS[cat] ?? cat} (
                  {count})
                </button>
              );
            })}
          </div>
        </div>

        {/* Module Grid */}
        {filteredModules.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[#3f4147] bg-[#2b2d31]/50 p-10 text-center text-sm text-[#949ba4]">
            找不到符合條件的模組。
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {filteredModules.map((mod) => (
              <ModuleCard
                key={mod.module_key}
                module={mod}
                busy={bulkBusy || busyKeys.has(mod.module_key)}
                canEdit={
                  (!mod.is_global_dev_only || Boolean(user?.is_developer)) &&
                  !bulkBusy &&
                  !busyKeys.has(mod.module_key)
                }
                onToggle={(m, next) => void handleToggle(m, next)}
                onConfigure={openEditor}
              />
            ))}
          </div>
        )}
      </div>

      {/* Module Configuration Modal */}
      <Modal
        open={Boolean(editingModule && resources)}
        onClose={requestCloseEditor}
        title={editingModule?.display_name ?? ""}
        subtitle={editingModule?.description}
        closeDisabled={savingDraft}
        closeOnEscape={!confirmDiscardOpen}
        onSubmit={(e) => void handleSaveDraft(e)}
        bodyClassName="space-y-5 px-6 py-5"
        footer={
          <>
            <button
              type="button"
              disabled={savingDraft}
              onClick={requestCloseEditor}
              className="rounded-lg px-4 py-2 text-sm font-medium text-[#dbdee1] transition hover:bg-[#35373c] disabled:opacity-50"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={savingDraft}
              className="inline-flex items-center gap-2 rounded-lg bg-[#5865f2] px-5 py-2 text-sm font-semibold text-white transition hover:bg-[#4752c4] disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Save className="h-4 w-4" />
              {savingDraft ? "儲存中..." : "儲存變更"}
            </button>
          </>
        }
      >
        {editingModule && resources && (
          <>
            <div className="flex items-center justify-between rounded-xl border border-[#3f4147] bg-[#232428] px-4 py-3">
              <div>
                <div className="text-sm font-semibold text-[#f2f3f5]">
                  模組啟用狀態
                </div>
                <div className="text-xs text-[#949ba4]">
                  停用後，本伺服器將無法執行此模組的斜線指令與背景排程。
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={draftEnabled}
                aria-label={`${draftEnabled ? "停用" : "啟用"} ${editingModule.display_name}`}
                onClick={() => setDraftEnabled((prev) => !prev)}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition ${
                  draftEnabled ? "bg-[#23a55a]" : "bg-[#4e5058]"
                }`}
              >
                <span
                  className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                    draftEnabled ? "translate-x-6" : "translate-x-1"
                  }`}
                />
              </button>
            </div>

            <FormValidationContext.Provider value={validationContextValue}>
              <ModuleConfigForm
                key={editingModule.module_key}
                guildId={guildId}
                moduleKey={editingModule.module_key}
                config={draftConfig}
                resources={resources}
                isDeveloper={Boolean(user?.is_developer)}
                onChange={setDraftConfig}
              />
            </FormValidationContext.Provider>
          </>
        )}
      </Modal>

      <ConfirmModal
        open={confirmBulkAction !== null}
        title={
          confirmBulkAction === "enable"
            ? "確認啟用全部模組"
            : "確認停用全部模組"
        }
        description={
          confirmBulkAction === "enable"
            ? "將一次啟用本伺服器的所有一般功能模組（不包含全域開發者系統模組）；現有模組細部設定會完整保留。"
            : "將一次停用本伺服器的所有一般功能模組（不包含全域開發者系統模組）；停用後現有設定仍會保留，隨時可重新啟用。"
        }
        confirmLabel={confirmBulkAction === "enable" ? "全部啟用" : "全部停用"}
        danger={confirmBulkAction === "disable"}
        loading={bulkBusy || busyKeys.size > 0}
        onConfirm={() => {
          if (confirmBulkAction) {
            void handleBulkToggle(confirmBulkAction === "enable");
          }
        }}
        onCancel={() => setConfirmBulkAction(null)}
      />

      <ConfirmModal
        open={confirmDiscardOpen}
        title="捨棄未儲存的變更"
        description="您有尚未儲存的模組設定變更，確定要關閉並捨棄這些變更嗎？"
        confirmLabel="捨棄變更"
        danger
        onConfirm={() => {
          fieldErrorsRef.current.clear();
          setFieldErrorCount(0);
          setConfirmDiscardOpen(false);
          setEditingKey(null);
        }}
        onCancel={() => setConfirmDiscardOpen(false)}
      />
    </>
  );
}
