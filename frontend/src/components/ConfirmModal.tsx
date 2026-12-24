import type { ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import { Modal } from "./Modal";

interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel = "確認",
  cancelLabel = "取消",
  danger = false,
  loading = false,
  onConfirm,
  onCancel,
}: ConfirmModalProps) {
  return (
    <Modal
      open={open}
      onClose={onCancel}
      title={title}
      titleIcon={
        danger ? <AlertTriangle className="h-5 w-5 text-rose-400" /> : undefined
      }
      closeDisabled={loading}
      maxWidthClass="max-w-md"
      bodyClassName="px-6 py-4 text-sm leading-relaxed text-[#dbdee1]"
      footer={
        <>
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="rounded-lg px-4 py-2 text-sm font-medium text-[#dbdee1] transition hover:bg-[#35373c] disabled:opacity-50"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={onConfirm}
            className={`rounded-lg px-4 py-2 text-sm font-medium text-white transition disabled:cursor-not-allowed disabled:opacity-60 ${
              danger
                ? "bg-[#da373c] hover:bg-[#a12828]"
                : "bg-[#5865f2] hover:bg-[#4752c4]"
            }`}
          >
            {loading ? "處理中..." : confirmLabel}
          </button>
        </>
      }
    >
      {description}
    </Modal>
  );
}
