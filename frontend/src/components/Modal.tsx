import { useEffect, useId, type FormEvent, type ReactNode } from "react";
import { X } from "lucide-react";

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  titleIcon?: ReactNode;
  closeDisabled?: boolean;
  closeOnEscape?: boolean;
  maxWidthClass?: string;
  bodyClassName?: string;
  footer?: ReactNode;
  onSubmit?: (e: FormEvent<HTMLFormElement>) => void;
  children: ReactNode;
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  titleIcon,
  closeDisabled = false,
  closeOnEscape = true,
  maxWidthClass = "max-w-2xl",
  bodyClassName = "px-6 py-5",
  footer,
  onSubmit,
  children,
}: ModalProps) {
  const titleId = useId();

  useEffect(() => {
    if (!open || !closeOnEscape) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !closeDisabled) {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, closeOnEscape, closeDisabled, onClose]);

  if (!open) return null;

  const headerNode = (
    <div className="flex items-start justify-between gap-4 border-b border-[#3f4147] px-4 py-4 sm:px-6">
      <div className="flex min-w-0 items-start gap-2.5">
        {titleIcon && <div className="mt-0.5 shrink-0">{titleIcon}</div>}
        <div className="min-w-0">
          <h2 id={titleId} className="text-lg font-bold text-[#f2f3f5]">
            {title}
          </h2>
          {subtitle && (
            <p className="mt-0.5 text-xs text-[#949ba4]">{subtitle}</p>
          )}
        </div>
      </div>
      <button
        type="button"
        disabled={closeDisabled}
        onClick={onClose}
        className="rounded-lg p-1.5 text-[#949ba4] transition hover:bg-[#35373c] hover:text-white disabled:opacity-50"
        aria-label="關閉視窗"
      >
        <X className="h-5 w-5" />
      </button>
    </div>
  );

  const bodyNode = (
    <div className={`flex-1 overflow-y-auto ${bodyClassName}`}>{children}</div>
  );

  const footerNode = footer ? (
    <div className="flex items-center justify-end gap-2.5 rounded-b-2xl border-t border-[#3f4147] bg-[#232428] px-4 py-4 sm:px-6">
      {footer}
    </div>
  ) : null;

  const containerClass = `flex max-h-[90vh] w-full ${maxWidthClass} flex-col rounded-2xl border border-[#3f4147] bg-[#2b2d31] shadow-2xl`;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-3 backdrop-blur-xs sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
    >
      {onSubmit ? (
        <form onSubmit={onSubmit} className={containerClass} noValidate>
          {headerNode}
          {bodyNode}
          {footerNode}
        </form>
      ) : (
        <div className={containerClass}>
          {headerNode}
          {bodyNode}
          {footerNode}
        </div>
      )}
    </div>
  );
}
