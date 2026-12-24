import type { EnrichPersonaDTO } from "../../types/api";

export interface PersonaDraft extends EnrichPersonaDTO {
  _key: string;
  _avatarRev: number;
}

export interface ProfileDraft {
  id: number | null;
  user_id: string;
  gender: string;
  status: boolean;
  online_remind: boolean;
  personas: PersonaDraft[];
}

export const MAX_CUSTOM_MESSAGES = 100;
export const WARN_CUSTOM_MESSAGES = 90;
export const MAX_CUSTOM_MESSAGE_LEN = 1900;
export const WARN_CUSTOM_MESSAGE_LEN = 1750;

const GENDER_LABELS: Record<string, string> = {
  Male: "男性",
  Female: "女性",
  Other: "其他",
};

export function formatGender(gender: string): string {
  return GENDER_LABELS[gender] ?? gender;
}

let nextAvatarRev = 1;
export function nextAvatarRevision(): number {
  return nextAvatarRev++;
}

/**
 * O(1) per-avatar dirty check decoupled from base64 string serialization.
 * Uses `_avatarRev` rather than running `JSON.stringify` across multi-MB avatar blobs.
 */
export function isProfileDraftDirty(
  draft: ProfileDraft | null,
  initial: ProfileDraft | null,
): boolean {
  if (!draft || !initial) return false;
  if (
    draft.id !== initial.id ||
    draft.user_id !== initial.user_id ||
    draft.gender !== initial.gender ||
    draft.status !== initial.status ||
    draft.online_remind !== initial.online_remind ||
    draft.personas.length !== initial.personas.length
  ) {
    return true;
  }
  for (let i = 0; i < draft.personas.length; i++) {
    const a = draft.personas[i];
    const b = initial.personas[i];
    if (
      a.id !== b.id ||
      a.name !== b.name ||
      a._avatarRev !== b._avatarRev ||
      a.custom_messages.length !== b.custom_messages.length
    ) {
      return true;
    }
    for (let j = 0; j < a.custom_messages.length; j++) {
      if (a.custom_messages[j] !== b.custom_messages[j]) {
        return true;
      }
    }
  }
  return false;
}
