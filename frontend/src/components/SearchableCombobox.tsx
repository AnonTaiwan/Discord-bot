import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, Search, X } from "lucide-react";

export interface ComboboxOption {
  id: string;
  label: string;
  group?: string;
  searchText?: string;
}

interface SharedComboboxProps<T extends ComboboxOption> {
  options: T[];
  label?: string;
  helperText?: string;
  placeholder?: string;
  searchPlaceholder?: string;
  emptyText?: string;
  disabled?: boolean;
  grouped?: boolean;
  defaultGroupLabel?: string;
  renderOption: (option: T, selected: boolean) => ReactNode;
}

interface SingleComboboxProps<T extends ComboboxOption>
  extends SharedComboboxProps<T> {
  mode: "single";
  value: string | null;
  onChange: (value: string | null) => void;
  clearable?: boolean;
  noneOptionLabel?: string;
  renderSelected: (option: T | null, rawValue: string | null) => ReactNode;
}

interface MultiComboboxProps<T extends ComboboxOption>
  extends SharedComboboxProps<T> {
  mode: "multiple";
  values: string[];
  onChange: (values: string[]) => void;
  removeChipLabel?: string;
  renderChip: (option: T | undefined, id: string) => ReactNode;
}

export type SearchableComboboxProps<T extends ComboboxOption> =
  | SingleComboboxProps<T>
  | MultiComboboxProps<T>;

export function SearchableCombobox<T extends ComboboxOption>(
  props: SearchableComboboxProps<T>,
) {
  const {
    options,
    label,
    helperText,
    placeholder = "請選擇...",
    searchPlaceholder = "搜尋...",
    emptyText = "找不到符合條件的項目",
    disabled = false,
    grouped = false,
    defaultGroupLabel = "其他",
    renderOption,
  } = props;

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [dropdownPos, setDropdownPos] = useState<{
    top: number;
    left: number;
    width: number;
    openUp: boolean;
  } | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLDivElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const singleTriggerRef = useRef<HTMLButtonElement>(null);
  const multiTriggerRef = useRef<HTMLDivElement>(null);

  const updateDropdownPosition = useCallback(() => {
    const el = triggerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const estimatedHeight = 296;
    const spaceBelow = window.innerHeight - rect.bottom - 12;
    const spaceAbove = rect.top - 12;
    const openUp = spaceBelow < estimatedHeight && spaceAbove > spaceBelow;
    setDropdownPos({
      top: openUp ? rect.top - 6 : rect.bottom + 6,
      left: rect.left,
      width: rect.width,
      openUp,
    });
  }, []);

  const optionMap = useMemo(
    () => new Map(options.map((opt) => [opt.id, opt])),
    [options],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter((opt) => {
      const haystack = (
        opt.searchText ?? `${opt.label} ${opt.group ?? ""} ${opt.id}`
      ).toLowerCase();
      return haystack.includes(q);
    });
  }, [options, query]);

  const groupedOptions = useMemo<[string, T[]][]>(() => {
    if (!grouped) return [["", filtered]];
    const map = new Map<string, T[]>();
    for (const opt of filtered) {
      const cat = opt.group || defaultGroupLabel;
      const list = map.get(cat);
      if (list) {
        list.push(opt);
      } else {
        map.set(cat, [opt]);
      }
    }
    return Array.from(map.entries());
  }, [filtered, grouped, defaultGroupLabel]);

  const toggleOpen = useCallback(() => {
    setOpen((prev) => {
      const next = !prev;
      if (next) {
        updateDropdownPosition();
      }
      return next;
    });
  }, [updateDropdownPosition]);

  useEffect(() => {
    if (!open || disabled) return;
    window.addEventListener("resize", updateDropdownPosition);
    window.addEventListener("scroll", updateDropdownPosition, true);
    return () => {
      window.removeEventListener("resize", updateDropdownPosition);
      window.removeEventListener("scroll", updateDropdownPosition, true);
    };
  }, [open, disabled, updateDropdownPosition]);

  useEffect(() => {
    if (!open || disabled) return;
    const handleOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      const inContainer = containerRef.current?.contains(target) ?? false;
      const inDropdown = dropdownRef.current?.contains(target) ?? false;
      if (!inContainer && !inDropdown) {
        setOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        setOpen(false);
        if (props.mode === "single") {
          singleTriggerRef.current?.focus();
        } else {
          multiTriggerRef.current?.focus();
        }
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKeyDown, { capture: true });
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKeyDown, { capture: true });
    };
  }, [open, disabled, props.mode]);

  const multiValues = props.mode === "multiple" ? props.values : null;
  const selectedSet = useMemo(
    () => new Set(multiValues ?? []),
    [multiValues],
  );

  const toggleMulti = (id: string) => {
    if (props.mode !== "multiple") return;
    if (selectedSet.has(id)) {
      props.onChange(props.values.filter((v) => v !== id));
    } else {
      props.onChange([...props.values, id]);
    }
  };

  return (
    <div ref={containerRef} className="relative min-w-0">
      {label && (
        <label className="mb-1.5 block text-sm font-medium text-[#dbdee1]">
          {label}
        </label>
      )}

      <div ref={triggerRef} className="min-w-0">
      {props.mode === "single" ? (
        <div
          className={`flex min-w-0 items-center justify-between rounded-lg border bg-[#1e1f22] px-3 py-2 text-sm transition ${
            disabled
              ? "cursor-not-allowed border-[#3f4147]/60 opacity-60"
              : open
                ? "border-[#5865f2] ring-2 ring-[#5865f2]/30"
                : "border-[#3f4147] hover:border-[#4e5058]"
          }`}
        >
          <button
            ref={singleTriggerRef}
            type="button"
            disabled={disabled}
            aria-expanded={open}
            aria-haspopup="listbox"
            onClick={toggleOpen}
            className="flex min-w-0 flex-1 items-center gap-2 truncate text-left focus:outline-none"
          >
            {props.value
              ? props.renderSelected(
                  optionMap.get(props.value) ?? null,
                  props.value,
                )
              : <span className="truncate text-[#949ba4]">{placeholder}</span>}
          </button>
          <div className="ml-2 flex shrink-0 items-center gap-1">
            {props.clearable !== false && props.value && !disabled && (
              <button
                type="button"
                onClick={() => props.onChange(null)}
                className="rounded p-0.5 text-[#949ba4] transition hover:bg-[#35373c] hover:text-[#f2f3f5]"
                aria-label="清除選取"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
            <ChevronDown
              className={`h-4 w-4 text-[#949ba4] transition ${open ? "rotate-180" : ""}`}
            />
          </div>
        </div>
      ) : (
        <div
          ref={multiTriggerRef}
          role="combobox"
          tabIndex={disabled ? -1 : 0}
          aria-expanded={open}
          aria-haspopup="listbox"
          aria-disabled={disabled}
          aria-label={label ?? placeholder}
          onClick={() => !disabled && toggleOpen()}
          onKeyDown={(e) => {
            if (disabled) return;
            if (
              (e.key === "Enter" || e.key === " ") &&
              e.target === e.currentTarget
            ) {
              e.preventDefault();
              toggleOpen();
            } else if (e.key === "Escape" && open) {
              e.preventDefault();
              e.stopPropagation();
              setOpen(false);
            }
          }}
          className={`flex min-h-[42px] min-w-0 flex-wrap items-center gap-1.5 rounded-lg border bg-[#1e1f22] px-2.5 py-1.5 text-sm transition focus:outline-none ${
            disabled
              ? "cursor-not-allowed border-[#3f4147]/60 opacity-60"
              : open
                ? "cursor-pointer border-[#5865f2] ring-2 ring-[#5865f2]/30"
                : "cursor-pointer border-[#3f4147] hover:border-[#4e5058] focus:border-[#5865f2] focus:ring-2 focus:ring-[#5865f2]/30"
          }`}
        >
          {props.values.length === 0 ? (
            <span className="px-1 text-[#949ba4]">{placeholder}</span>
          ) : (
            props.values.map((id) => (
              <span
                key={id}
                className="inline-flex max-w-full items-center gap-1.5 rounded-md bg-[#2b2d31] px-2 py-0.5 text-xs text-[#f2f3f5] ring-1 ring-[#3f4147]"
              >
                {props.renderChip(optionMap.get(id), id)}
                {!disabled && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      toggleMulti(id);
                    }}
                    className="rounded p-0.5 text-[#949ba4] hover:bg-[#3f4147] hover:text-white"
                    aria-label={props.removeChipLabel ?? "移除項目"}
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </span>
            ))
          )}
          <ChevronDown
            className={`ml-auto h-4 w-4 shrink-0 text-[#949ba4] transition ${open ? "rotate-180" : ""}`}
          />
        </div>
      )}
      </div>

      {open &&
        !disabled &&
        dropdownPos &&
        createPortal(
          <div
            ref={dropdownRef}
            style={{
              position: "fixed",
              left: dropdownPos.left,
              width: dropdownPos.width,
              ...(dropdownPos.openUp
                ? { bottom: window.innerHeight - dropdownPos.top }
                : { top: dropdownPos.top }),
            }}
            className="z-[60] rounded-lg border border-[#3f4147] bg-[#2b2d31] shadow-2xl"
          >
          <div className="flex items-center gap-2 border-b border-[#3f4147] px-3 py-2">
            <Search className="h-4 w-4 shrink-0 text-[#949ba4]" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={searchPlaceholder}
              className="w-full bg-transparent text-sm text-[#f2f3f5] placeholder-[#949ba4] focus:outline-none"
              autoFocus
            />
          </div>
          <div className="max-h-60 overflow-y-auto p-1.5">
            {props.mode === "single" && props.clearable !== false && (
              <button
                type="button"
                onClick={() => {
                  props.onChange(null);
                  setOpen(false);
                }}
                className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-sm transition hover:bg-[#35373c] ${
                  props.value === null
                    ? "bg-[#5865f2]/20 text-[#f2f3f5]"
                    : "text-[#949ba4]"
                }`}
              >
                <span>{props.noneOptionLabel ?? "不指定（未設定）"}</span>
                {props.value === null && (
                  <Check className="h-4 w-4 text-[#5865f2]" />
                )}
              </button>
            )}

            {filtered.length === 0 ? (
              <div className="px-3 py-4 text-center text-xs text-[#949ba4]">
                {emptyText}
              </div>
            ) : (
              groupedOptions.map(([groupName, items]) => (
                <div key={groupName || "__all__"} className={grouped ? "mt-1" : ""}>
                  {grouped && groupName && (
                    <div className="px-2.5 py-1 text-[11px] font-semibold tracking-wider text-[#949ba4] uppercase">
                      {groupName}
                    </div>
                  )}
                  {items.map((opt) => {
                    const isSelected =
                      props.mode === "single"
                        ? opt.id === props.value
                        : selectedSet.has(opt.id);
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => {
                          if (props.mode === "single") {
                            props.onChange(opt.id);
                            setOpen(false);
                            setQuery("");
                          } else {
                            toggleMulti(opt.id);
                          }
                        }}
                        className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-sm transition hover:bg-[#35373c] ${
                          isSelected
                            ? "bg-[#5865f2]/20 text-white"
                            : "text-[#dbdee1]"
                        }`}
                      >
                        <span className="flex min-w-0 flex-1 items-center gap-2 truncate">
                          {renderOption(opt, isSelected)}
                        </span>
                        {isSelected && (
                          <Check className="h-4 w-4 shrink-0 text-[#5865f2]" />
                        )}
                      </button>
                    );
                  })}
                </div>
              ))
            )}
          </div>
        </div>,
          document.body,
        )}

      {helperText && <p className="mt-1 text-xs text-[#949ba4]">{helperText}</p>}
    </div>
  );
}
