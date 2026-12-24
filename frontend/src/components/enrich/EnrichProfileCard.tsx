import { memo } from "react";
import { Edit3, Image as ImageIcon, Trash2, User as UserIcon } from "lucide-react";
import type { EnrichProfileDTO } from "../../types/api";
import { toAvatarDataUri } from "../../utils/image";
import { formatGender } from "./types";

export const EnrichProfileCard = memo(function EnrichProfileCard({
  profile,
  onEdit,
  onDelete,
}: {
  profile: EnrichProfileDTO;
  onEdit: (profile: EnrichProfileDTO) => void;
  onDelete: (profile: EnrichProfileDTO) => void;
}) {
  const member = profile.user;
  const displayName =
    member?.display_name || member?.username || `使用者 ${profile.user_id}`;
  const subtitle = member?.username
    ? `@${member.username} · ${profile.user_id}`
    : member && !member.in_guild
      ? `已離開伺服器 · ${profile.user_id}`
      : profile.user_id;

  return (
    <div className="flex flex-col justify-between rounded-xl border border-[#3f4147] bg-[#2b2d31] p-4">
      <div>
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2.5">
              {member?.avatar_url ? (
                <img
                  src={member.avatar_url}
                  alt={displayName}
                  className="h-9 w-9 shrink-0 rounded-full object-cover"
                />
              ) : (
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#35373c] text-[#949ba4]">
                  <UserIcon className="h-4 w-4" />
                </div>
              )}
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold text-[#f2f3f5]">
                  {displayName}
                </div>
                <div className="truncate font-mono text-[11px] text-[#949ba4]">
                  {subtitle}
                </div>
              </div>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
              <span className="rounded-full bg-[#35373c] px-2 py-0.5 text-[#dbdee1]">
                性別：{formatGender(profile.gender)}
              </span>
              <span
                className={`rounded-full px-2 py-0.5 ${
                  profile.status
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-[#3f4147] text-[#949ba4]"
                }`}
              >
                {profile.status ? "已啟用" : "已暫停"}
              </span>
              {profile.online_remind && (
                <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 text-indigo-300">
                  上線提醒
                </span>
              )}
            </div>
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => onEdit(profile)}
              className="rounded-lg p-1.5 text-[#b5bac1] transition hover:bg-[#35373c] hover:text-white"
              aria-label="編輯檔案"
            >
              <Edit3 className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => onDelete(profile)}
              className="rounded-lg p-1.5 text-[#b5bac1] transition hover:bg-rose-500/15 hover:text-rose-300"
              aria-label="刪除檔案"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Personas Preview */}
        <div className="mt-4 space-y-2">
          {profile.personas.length === 0 ? (
            <div className="text-xs text-[#949ba4]">尚無分身資料</div>
          ) : (
            profile.personas.map((persona, idx) => {
              const avatar = toAvatarDataUri(persona.avatar_b64);
              return (
                <div
                  key={persona.id ?? `${persona.name}-${idx}`}
                  className="flex items-center gap-3 rounded-lg bg-[#232428] p-2.5"
                >
                  {avatar ? (
                    <img
                      src={avatar}
                      alt={persona.name}
                      className="h-9 w-9 shrink-0 rounded-full object-cover"
                    />
                  ) : (
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#35373c] text-[#949ba4]">
                      <ImageIcon className="h-4 w-4" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-[#f2f3f5]">
                      {persona.name}
                    </div>
                    <div className="text-xs text-[#949ba4]">
                      {persona.custom_messages.length} 則自訂語錄
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
});
