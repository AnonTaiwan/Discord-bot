import type { Dispatch, FormEvent, SetStateAction } from "react";
import { Image as ImageIcon, Plus, Save, Trash2, Upload } from "lucide-react";
import { MAX_ENRICH_PERSONAS } from "../../types/api";
import { toAvatarDataUri } from "../../utils/image";
import { Modal } from "../Modal";
import { createItemKey } from "../module-forms/helpers";
import {
  MAX_CUSTOM_MESSAGES,
  MAX_CUSTOM_MESSAGE_LEN,
  WARN_CUSTOM_MESSAGES,
  WARN_CUSTOM_MESSAGE_LEN,
  nextAvatarRevision,
  type ProfileDraft,
} from "./types";

const INPUT_CLASS =
  "w-full rounded-lg border border-[#3f4147] bg-[#1e1f22] px-3 py-2 text-sm text-[#f2f3f5] placeholder-[#949ba4] focus:border-[#5865f2] focus:outline-none";

export function EnrichProfileModal({
  draft,
  initialDraft,
  saving,
  confirmDiscardOpen,
  setDraft,
  onClose,
  onSubmit,
  onAvatarFile,
}: {
  draft: ProfileDraft | null;
  initialDraft: ProfileDraft | null;
  saving: boolean;
  confirmDiscardOpen: boolean;
  setDraft: Dispatch<SetStateAction<ProfileDraft | null>>;
  onClose: () => void;
  onSubmit: (e: FormEvent<HTMLFormElement>) => void;
  onAvatarFile: (personaKey: string, file: File | null) => void;
}) {
  return (
    <Modal
      open={draft !== null}
      onClose={onClose}
      title={
        draft?.id === null ? "新增 Enrich 成員檔案" : "編輯 Enrich 成員檔案"
      }
      closeDisabled={saving}
      closeOnEscape={!confirmDiscardOpen}
      onSubmit={onSubmit}
      bodyClassName="space-y-5 px-6 py-5"
      footer={
        <>
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            className="rounded-lg px-4 py-2 text-sm font-medium text-[#dbdee1] hover:bg-[#35373c] disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-lg bg-[#5865f2] px-5 py-2 text-sm font-semibold text-white hover:bg-[#4752c4] disabled:opacity-60"
          >
            <Save className="h-4 w-4" />
            {saving ? "儲存中..." : "儲存檔案"}
          </button>
        </>
      }
    >
      {draft && (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-sm font-medium text-[#dbdee1]">
                Discord 使用者 ID
              </label>
              <input
                type="text"
                disabled={draft.id !== null}
                value={draft.user_id}
                onChange={(e) =>
                  setDraft((prev) =>
                    prev ? { ...prev, user_id: e.target.value.trim() } : prev,
                  )
                }
                placeholder="例如：123456789012345678"
                className={`${INPUT_CLASS} font-mono`}
                required
              />
            </div>
            <div>
              <label className="mb-1.5 block text-sm font-medium text-[#dbdee1]">
                稱謂／性別標記
              </label>
              <select
                value={draft.gender}
                onChange={(e) =>
                  setDraft((prev) =>
                    prev ? { ...prev, gender: e.target.value } : prev,
                  )
                }
                className={INPUT_CLASS}
              >
                <option value="Male">男性</option>
                <option value="Female">女性</option>
                <option value="Other">其他</option>
                {draft.gender &&
                  !["Male", "Female", "Other"].includes(draft.gender) && (
                    <option value={draft.gender}>{draft.gender}</option>
                  )}
              </select>
            </div>
          </div>

          <div className="flex flex-wrap gap-6">
            <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-[#dbdee1]">
              <input
                type="checkbox"
                checked={draft.status}
                onChange={(e) =>
                  setDraft((prev) =>
                    prev ? { ...prev, status: e.target.checked } : prev,
                  )
                }
                className="h-4 w-4 accent-[#5865f2]"
              />
              啟用分身語錄
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-[#dbdee1]">
              <input
                type="checkbox"
                checked={draft.online_remind}
                onChange={(e) =>
                  setDraft((prev) =>
                    prev ? { ...prev, online_remind: e.target.checked } : prev,
                  )
                }
                className="h-4 w-4 accent-[#5865f2]"
              />
              啟用上線提醒
            </label>
          </div>

          {/* Personas Editor */}
          <div className="border-t border-[#3f4147] pt-4">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-sm font-semibold text-[#f2f3f5]">
                分身清單 ({draft.personas.length}/{MAX_ENRICH_PERSONAS})
              </span>
              <button
                type="button"
                disabled={draft.personas.length >= MAX_ENRICH_PERSONAS}
                onClick={() => {
                  const key = createItemKey();
                  setDraft((prev) =>
                    prev
                      ? {
                          ...prev,
                          personas: [
                            ...prev.personas,
                            {
                              _key: key,
                              _avatarRev: 0,
                              name: "",
                              avatar_b64: null,
                              custom_messages: [],
                            },
                          ],
                        }
                      : prev,
                  );
                }}
                className="inline-flex items-center gap-1 rounded-md bg-[#35373c] px-2.5 py-1 text-xs text-[#f2f3f5] hover:bg-[#404249] disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" />
                新增分身
              </button>
            </div>

            <div className="space-y-4">
              {draft.personas.map((persona, pIdx) => {
                const previewSrc = toAvatarDataUri(persona.avatar_b64);
                const nonEmptyMessages = persona.custom_messages
                  .map((m) => m.trim())
                  .filter(Boolean);
                const lineCount = nonEmptyMessages.length;
                const maxLineLen = nonEmptyMessages.reduce(
                  (max, m) => Math.max(max, m.length),
                  0,
                );
                const overLineLimit = lineCount > MAX_CUSTOM_MESSAGES;
                const nearLineLimit =
                  !overLineLimit && lineCount >= WARN_CUSTOM_MESSAGES;
                const overCharLimit = maxLineLen > MAX_CUSTOM_MESSAGE_LEN;
                const nearCharLimit =
                  !overCharLimit && maxLineLen >= WARN_CUSTOM_MESSAGE_LEN;

                const initialPersona = initialDraft?.personas.find(
                  (p) => p._key === persona._key,
                );

                return (
                  <div
                    key={persona._key}
                    className="space-y-3 rounded-xl border border-[#3f4147] bg-[#232428] p-4"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-[#949ba4]">
                        分身 #{pIdx + 1}
                      </span>
                      <button
                        type="button"
                        aria-label={`移除分身 #${pIdx + 1}`}
                        onClick={() =>
                          setDraft((prev) =>
                            prev
                              ? {
                                  ...prev,
                                  personas: prev.personas.filter(
                                    (p) => p._key !== persona._key,
                                  ),
                                }
                              : prev,
                          )
                        }
                        className="rounded p-1 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>

                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                      <div className="flex items-center gap-3">
                        {previewSrc ? (
                          <img
                            src={previewSrc}
                            alt="頭像預覽"
                            className="h-12 w-12 shrink-0 rounded-full object-cover ring-2 ring-[#3f4147]"
                          />
                        ) : (
                          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[#35373c] text-[#949ba4]">
                            <ImageIcon className="h-5 w-5" />
                          </div>
                        )}
                        <div className="flex items-center gap-1.5">
                          <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg bg-[#35373c] px-2.5 py-1.5 text-xs font-medium text-[#f2f3f5] focus-within:ring-2 focus-within:ring-[#5865f2] hover:bg-[#404249]">
                            <Upload className="h-3.5 w-3.5" />
                            上傳頭像
                            <input
                              type="file"
                              accept="image/png,image/jpeg,image/webp,image/gif"
                              className="sr-only"
                              onChange={(e) => {
                                const file = e.target.files?.[0] ?? null;
                                e.target.value = "";
                                onAvatarFile(persona._key, file);
                              }}
                            />
                          </label>
                          {persona.avatar_b64 && (
                            <button
                              type="button"
                              onClick={() => {
                                onAvatarFile(persona._key, null);
                                const nextRev =
                                  initialPersona &&
                                  initialPersona.avatar_b64 === null
                                    ? initialPersona._avatarRev
                                    : nextAvatarRevision();
                                setDraft((prev) => {
                                  if (!prev) return prev;
                                  const personas = prev.personas.map((p) =>
                                    p._key === persona._key
                                      ? {
                                          ...p,
                                          avatar_b64: null,
                                          _avatarRev: nextRev,
                                        }
                                      : p,
                                  );
                                  return { ...prev, personas };
                                });
                              }}
                              className="rounded-lg px-2 py-1.5 text-xs text-[#949ba4] hover:text-rose-300"
                            >
                              清除
                            </button>
                          )}
                        </div>
                      </div>

                      <div className="flex-1">
                        <input
                          type="text"
                          maxLength={80}
                          value={persona.name}
                          onChange={(e) =>
                            setDraft((prev) => {
                              if (!prev) return prev;
                              const personas = prev.personas.map((p) =>
                                p._key === persona._key
                                  ? { ...p, name: e.target.value }
                                  : p,
                              );
                              return { ...prev, personas };
                            })
                          }
                          placeholder="輸入分身顯示名稱..."
                          className={INPUT_CLASS}
                          required
                        />
                      </div>
                    </div>

                    <div>
                      <div className="mb-1 flex items-center justify-between gap-2">
                        <label className="text-xs font-medium text-[#b5bac1]">
                          自訂語錄（每行一則，最多 {MAX_CUSTOM_MESSAGES} 則，單行上限{" "}
                          {MAX_CUSTOM_MESSAGE_LEN.toLocaleString()} 字元）
                        </label>
                        <span
                          className={`shrink-0 whitespace-nowrap text-[11px] font-medium ${
                            overLineLimit
                              ? "text-rose-300"
                              : nearLineLimit
                                ? "text-amber-300"
                                : "text-[#949ba4]"
                          }`}
                        >
                          {lineCount} / {MAX_CUSTOM_MESSAGES} 則
                        </span>
                      </div>
                      <textarea
                        rows={3}
                        value={persona.custom_messages.join("\n")}
                        onChange={(e) =>
                          setDraft((prev) => {
                            if (!prev) return prev;
                            const lines =
                              e.target.value === ""
                                ? []
                                : e.target.value.split("\n");
                            const personas = prev.personas.map((p) =>
                              p._key === persona._key
                                ? { ...p, custom_messages: lines }
                                : p,
                            );
                            return { ...prev, personas };
                          })
                        }
                        placeholder="每行輸入一則語錄..."
                        className={INPUT_CLASS}
                      />
                      {(overLineLimit ||
                        nearLineLimit ||
                        overCharLimit ||
                        nearCharLimit) && (
                        <div className="mt-1 space-y-0.5 text-xs">
                          {overLineLimit && (
                            <p className="text-rose-300">
                              已超過 {MAX_CUSTOM_MESSAGES} 則語錄上限，請刪減多餘行數後再儲存。
                            </p>
                          )}
                          {nearLineLimit && (
                            <p className="text-amber-300">
                              語錄數量即將達到 {MAX_CUSTOM_MESSAGES} 則上限。
                            </p>
                          )}
                          {overCharLimit && (
                            <p className="text-rose-300">
                              有單則語錄超過{" "}
                              {MAX_CUSTOM_MESSAGE_LEN.toLocaleString()} 字元上限（目前最長{" "}
                              {maxLineLen.toLocaleString()} 字元），請縮短內容後再儲存。
                            </p>
                          )}
                          {nearCharLimit && (
                            <p className="text-amber-300">
                              有單則語錄接近{" "}
                              {MAX_CUSTOM_MESSAGE_LEN.toLocaleString()} 字元上限（目前最長{" "}
                              {maxLineLen.toLocaleString()} 字元）。
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}
    </Modal>
  );
}
