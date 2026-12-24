import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Plus, Sparkles } from "lucide-react";
import { api, ApiError } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { EnrichProfileCard } from "../components/enrich/EnrichProfileCard";
import { EnrichProfileModal } from "../components/enrich/EnrichProfileModal";
import {
  MAX_CUSTOM_MESSAGES,
  MAX_CUSTOM_MESSAGE_LEN,
  isProfileDraftDirty,
  nextAvatarRevision,
  type ProfileDraft,
} from "../components/enrich/types";
import { createItemKey } from "../components/module-forms/helpers";
import { useGuild } from "../context/useGuild";
import { useToast } from "../context/useToast";
import {
  MAX_ENRICH_AVATAR_B64_LEN,
  MAX_ENRICH_PROFILES_PER_GUILD,
  type EnrichPersonaDTO,
  type EnrichProfileDTO,
} from "../types/api";
import { ALLOWED_IMAGE_TYPES, isSafeImageDataUri } from "../utils/image";

const MAX_ENRICH_AVATAR_RAW_BYTES = Math.floor(
  (MAX_ENRICH_AVATAR_B64_LEN * 3) / 4,
);

export function GuildEnrichPage() {
  const { guildId } = useGuild();
  const toast = useToast();

  const [profiles, setProfiles] = useState<EnrichProfileDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [draft, setDraft] = useState<ProfileDraft | null>(null);
  const [initialDraft, setInitialDraft] = useState<ProfileDraft | null>(null);
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<EnrichProfileDTO | null>(
    null,
  );
  const [deleting, setDeleting] = useState(false);

  const isMountedRef = useRef(true);
  const sessionGenRef = useRef(0);
  const saveLockRef = useRef(false);
  const deleteLockRef = useRef(false);
  const avatarReadSeqRef = useRef<Map<string, number>>(new Map());
  const modalSessionRef = useRef(0);

  const isDraftDirty = useMemo(
    () => isProfileDraftDirty(draft, initialDraft),
    [draft, initialDraft],
  );

  useEffect(() => {
    isMountedRef.current = true;
    const gen = ++sessionGenRef.current;
    const controller = new AbortController();

    const loadProfiles = async () => {
      try {
        const res = await api.listEnrichProfiles(guildId, controller.signal);
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setProfiles(res.profiles);
          setErrorMsg(null);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!isMountedRef.current || sessionGenRef.current !== gen) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "無法載入分身與語錄設定，請稍後再試。";
        setErrorMsg(msg);
        toast.error(msg);
      } finally {
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setLoading(false);
        }
      }
    };

    if (guildId) {
      void loadProfiles();
    }

    return () => {
      isMountedRef.current = false;
      sessionGenRef.current += 1;
      controller.abort();
    };
  }, [guildId, toast]);

  const atProfileCap = profiles.length >= MAX_ENRICH_PROFILES_PER_GUILD;

  const openCreateModal = () => {
    if (atProfileCap) {
      toast.error(
        `本伺服器最多僅能建立 ${MAX_ENRICH_PROFILES_PER_GUILD} 筆成員分身檔案。`,
      );
      return;
    }
    modalSessionRef.current += 1;
    avatarReadSeqRef.current.clear();
    const nextDraft: ProfileDraft = {
      id: null,
      user_id: "",
      gender: "Male",
      status: true,
      online_remind: false,
      personas: [
        {
          _key: createItemKey(),
          _avatarRev: 0,
          name: "",
          avatar_b64: null,
          custom_messages: [],
        },
      ],
    };
    setDraft(nextDraft);
    setInitialDraft(nextDraft);
    setConfirmDiscardOpen(false);
  };

  const openEditModal = useCallback((profile: EnrichProfileDTO) => {
    modalSessionRef.current += 1;
    avatarReadSeqRef.current.clear();
    const nextDraft: ProfileDraft = {
      id: profile.id,
      user_id: profile.user_id,
      gender: profile.gender,
      status: profile.status,
      online_remind: profile.online_remind,
      personas: profile.personas.map((p) => ({
        _key: createItemKey(),
        _avatarRev: 0,
        id: p.id,
        name: p.name,
        avatar_b64: p.avatar_b64,
        custom_messages: [...p.custom_messages],
      })),
    };
    setDraft(nextDraft);
    setInitialDraft(nextDraft);
    setConfirmDiscardOpen(false);
  }, []);

  const requestCloseModal = useCallback(() => {
    if (saving) return;
    if (isDraftDirty) {
      setConfirmDiscardOpen(true);
      return;
    }
    modalSessionRef.current += 1;
    setDraft(null);
    setInitialDraft(null);
  }, [saving, isDraftDirty]);

  const handleAvatarFile = (personaKey: string, file: File | null) => {
    const nextSeq = (avatarReadSeqRef.current.get(personaKey) ?? 0) + 1;
    avatarReadSeqRef.current.set(personaKey, nextSeq);
    if (!file) return;
    if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
      toast.error("僅支援 PNG、JPEG、WebP 或 GIF 格式的圖片檔案。");
      return;
    }
    if (file.size > MAX_ENRICH_AVATAR_RAW_BYTES) {
      toast.error(
        "頭像圖片經 Base64 編碼後超過 512 KB 上限，請壓縮後再上傳。",
      );
      return;
    }

    const sessionAtStart = modalSessionRef.current;
    const genAtStart = sessionGenRef.current;

    const reader = new FileReader();
    reader.onerror = () => {
      if (
        !isMountedRef.current ||
        modalSessionRef.current !== sessionAtStart ||
        sessionGenRef.current !== genAtStart ||
        avatarReadSeqRef.current.get(personaKey) !== nextSeq
      ) {
        return;
      }
      toast.error("讀取圖片檔案失敗，請確認檔案未損毀後重試。");
    };
    reader.onload = () => {
      if (
        !isMountedRef.current ||
        modalSessionRef.current !== sessionAtStart ||
        sessionGenRef.current !== genAtStart ||
        avatarReadSeqRef.current.get(personaKey) !== nextSeq
      ) {
        return;
      }
      const result = typeof reader.result === "string" ? reader.result : "";
      if (!isSafeImageDataUri(result)) {
        toast.error("圖片格式不正確，請選擇 PNG、JPEG、WebP 或 GIF 圖片。");
        return;
      }
      const commaIdx = result.indexOf(",");
      const rawB64 = commaIdx >= 0 ? result.slice(commaIdx + 1) : result;
      if (rawB64.length > MAX_ENRICH_AVATAR_B64_LEN) {
        toast.error(
          "頭像圖片經 Base64 編碼後超過 512 KB 上限，請壓縮後再上傳。",
        );
        return;
      }
      const rev = nextAvatarRevision();
      setDraft((prev) => {
        if (!prev) return prev;
        const personas = prev.personas.map((p) =>
          p._key === personaKey
            ? { ...p, avatar_b64: rawB64, _avatarRev: rev }
            : p,
        );
        return { ...prev, personas };
      });
    };
    reader.readAsDataURL(file);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guildId || !draft || saveLockRef.current) return;

    if (draft.id === null) {
      if (atProfileCap) {
        toast.error(
          `本伺服器最多僅能建立 ${MAX_ENRICH_PROFILES_PER_GUILD} 筆成員分身檔案。`,
        );
        return;
      }
      if (!/^[1-9]\d*$/.test(draft.user_id.trim())) {
        toast.error("請輸入有效的 Discord 使用者 ID（純數字）。");
        return;
      }
    }

    const cleanedPersonas: EnrichPersonaDTO[] = [];
    const seenPersonaNames = new Set<string>();
    for (let idx = 0; idx < draft.personas.length; idx++) {
      const p = draft.personas[idx];
      const trimmedName = p.name.trim();
      if (!trimmedName) {
        toast.error("每個分身都必須填寫名稱。");
        return;
      }
      if (seenPersonaNames.has(trimmedName)) {
        toast.error(`分身名稱「${trimmedName}」重複，請使用不同的分身名稱。`);
        return;
      }
      seenPersonaNames.add(trimmedName);
      const messages = p.custom_messages.map((m) => m.trim()).filter(Boolean);
      if (messages.length > MAX_CUSTOM_MESSAGES) {
        toast.error(
          `分身「${trimmedName}」的自訂語錄超過 ${MAX_CUSTOM_MESSAGES} 則上限（目前 ${messages.length} 則）。`,
        );
        return;
      }
      const overlongIdx = messages.findIndex(
        (m) => m.length > MAX_CUSTOM_MESSAGE_LEN,
      );
      if (overlongIdx >= 0) {
        toast.error(
          `分身「${trimmedName}」第 ${overlongIdx + 1} 則語錄超過 ${MAX_CUSTOM_MESSAGE_LEN.toLocaleString()} 字元上限。`,
        );
        return;
      }
      cleanedPersonas.push({
        ...(p.id !== undefined ? { id: p.id } : {}),
        name: trimmedName,
        avatar_b64: p.avatar_b64,
        custom_messages: messages,
      });
    }

    const gen = sessionGenRef.current;
    saveLockRef.current = true;
    setSaving(true);
    try {
      if (draft.id === null) {
        const created = await api.createEnrichProfile(guildId, {
          user_id: draft.user_id.trim(),
          gender: draft.gender.trim() || "Male",
          status: draft.status,
          online_remind: draft.online_remind,
          personas: cleanedPersonas,
        });
        if (!isMountedRef.current || sessionGenRef.current !== gen) return;
        setProfiles((prev) => [...prev, created]);
        toast.success("已建立分身語錄檔案。");
      } else {
        const updated = await api.updateEnrichProfile(guildId, draft.id, {
          gender: draft.gender.trim() || "Male",
          status: draft.status,
          online_remind: draft.online_remind,
          personas: cleanedPersonas,
        });
        if (!isMountedRef.current || sessionGenRef.current !== gen) return;
        setProfiles((prev) =>
          prev.map((p) => (p.id === updated.id ? updated : p)),
        );
        toast.success("已更新分身語錄檔案。");
      }
      modalSessionRef.current += 1;
      setDraft(null);
      setInitialDraft(null);
      setConfirmDiscardOpen(false);
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError ? err.message : "儲存分身檔案失敗，請重試。",
      );
    } finally {
      saveLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setSaving(false);
      }
    }
  };

  const handleConfirmDelete = async () => {
    if (!guildId || !deleteTarget || deleteLockRef.current) return;
    const gen = sessionGenRef.current;
    const targetId = deleteTarget.id;
    deleteLockRef.current = true;
    setDeleting(true);
    try {
      await api.deleteEnrichProfile(guildId, targetId);
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      setProfiles((prev) => prev.filter((p) => p.id !== targetId));
      toast.success("已刪除該成員的分身語錄檔案。");
      setDeleteTarget(null);
    } catch (err) {
      if (!isMountedRef.current || sessionGenRef.current !== gen) return;
      toast.error(
        err instanceof ApiError ? err.message : "刪除檔案失敗，請重試。",
      );
    } finally {
      deleteLockRef.current = false;
      if (isMountedRef.current && sessionGenRef.current === gen) {
        setDeleting(false);
      }
    }
  };

  return (
    <>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-[#f2f3f5]">
              成員分身檔案 ({profiles.length}/{MAX_ENRICH_PROFILES_PER_GUILD})
            </h2>
            <p className="mt-0.5 text-xs text-[#949ba4]">
              設定透過 Webhook 發送語錄的分身名稱、頭像（Base64 上限 512 KB）與自訂語錄清單。
            </p>
          </div>
          <button
            type="button"
            disabled={atProfileCap}
            title={
              atProfileCap
                ? `已達伺服器上限（${MAX_ENRICH_PROFILES_PER_GUILD} 筆）`
                : undefined
            }
            onClick={openCreateModal}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#5865f2] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#4752c4] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            新增成員檔案
          </button>
        </div>

        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2">
            {[1, 2, 3, 4].map((i) => (
              <div
                key={i}
                className="h-40 animate-pulse rounded-xl border border-[#3f4147] bg-[#2b2d31]"
              />
            ))}
          </div>
        ) : errorMsg ? (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-200">
            {errorMsg}
          </div>
        ) : profiles.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[#3f4147] bg-[#2b2d31]/50 p-10 text-center">
            <Sparkles className="mx-auto h-8 w-8 text-[#949ba4]" />
            <p className="mt-3 text-sm text-[#dbdee1]">
              尚未建立任何 Enrich 分身檔案
            </p>
            <p className="mt-1 text-xs text-[#949ba4]">
              點選「新增成員檔案」按鈕，開始設定第一位成員的分身與語錄。
            </p>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {profiles.map((profile) => (
              <EnrichProfileCard
                key={profile.id}
                profile={profile}
                onEdit={openEditModal}
                onDelete={setDeleteTarget}
              />
            ))}
          </div>
        )}
      </div>

      <EnrichProfileModal
        draft={draft}
        initialDraft={initialDraft}
        saving={saving}
        confirmDiscardOpen={confirmDiscardOpen}
        setDraft={setDraft}
        onClose={requestCloseModal}
        onSubmit={(e) => void handleSave(e)}
        onAvatarFile={handleAvatarFile}
      />

      <ConfirmModal
        open={confirmDiscardOpen}
        title="捨棄未儲存的變更"
        description="您有尚未儲存的分身與語錄變更，確定要關閉並捨棄這些變更嗎？"
        confirmLabel="捨棄變更"
        danger
        onConfirm={() => {
          modalSessionRef.current += 1;
          setConfirmDiscardOpen(false);
          setDraft(null);
          setInitialDraft(null);
        }}
        onCancel={() => setConfirmDiscardOpen(false)}
      />

      <ConfirmModal
        open={deleteTarget !== null}
        title="刪除分身語錄檔案"
        description={
          <>
            確定要刪除使用者{" "}
            {deleteTarget?.user?.display_name ? (
              <>
                <span className="font-semibold text-[#f2f3f5]">
                  {deleteTarget.user.display_name}
                </span>{" "}
                （
                <code className="rounded bg-[#1e1f22] px-1.5 py-0.5 font-mono text-rose-300">
                  {deleteTarget.user_id}
                </code>
                ）
              </>
            ) : (
              <code className="rounded bg-[#1e1f22] px-1.5 py-0.5 font-mono text-rose-300">
                {deleteTarget?.user_id}
              </code>
            )}{" "}
            的分身檔案與所有關聯語錄嗎？此操作無法復原。
          </>
        }
        confirmLabel="確認刪除"
        danger
        loading={deleting}
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </>
  );
}
