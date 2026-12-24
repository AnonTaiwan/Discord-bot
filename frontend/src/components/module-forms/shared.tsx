import { useEffect, useId, useState } from "react";
import { Lock, Plus, Trash2 } from "lucide-react";
import type { Snowflake } from "../../types/api";
import {
  INPUT_CLASS,
  LABEL_CLASS,
  createItemKey,
  isValidSnowflake,
} from "./helpers";
import { useFormValidation } from "./validationContext";

function stringArraysEqual(
  a: readonly string[],
  b: readonly string[],
): boolean {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

export function ToggleRow({
  label,
  description,
  checked,
  disabled = false,
  onChange,
  badge,
}: {
  label: string;
  description?: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (next: boolean) => void;
  badge?: string;
}) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-lg border border-[#3f4147]/80 bg-[#232428] p-3.5">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-[#f2f3f5]">{label}</span>
          {badge && (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-300 ring-1 ring-amber-500/30">
              <Lock className="h-3 w-3" />
              {badge}
            </span>
          )}
        </div>
        {description && (
          <p className="mt-1 text-xs leading-relaxed text-[#949ba4]">
            {description}
          </p>
        )}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 inline-flex h-6 w-11 shrink-0 items-center rounded-full transition ${
          disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer"
        } ${checked ? "bg-[#23a55a]" : "bg-[#4e5058]"}`}
      >
        <span
          className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
            checked ? "translate-x-6" : "translate-x-1"
          }`}
        />
      </button>
    </div>
  );
}

export function HourGridPicker({
  label,
  hours,
  onChange,
  helperText,
}: {
  label: string;
  hours: number[];
  onChange: (next: number[]) => void;
  helperText?: string;
}) {
  const selected = new Set(hours);
  const toggleHour = (h: number) => {
    if (selected.has(h)) {
      onChange(hours.filter((x) => x !== h).sort((a, b) => a - b));
    } else {
      onChange([...hours, h].sort((a, b) => a - b));
    }
  };
  return (
    <div>
      <label className={LABEL_CLASS}>{label}</label>
      <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-6 md:grid-cols-8">
        {Array.from({ length: 24 }, (_, h) => {
          const active = selected.has(h);
          return (
            <button
              key={h}
              type="button"
              aria-pressed={active}
              onClick={() => toggleHour(h)}
              className={`rounded-md border px-1.5 py-1.5 text-center font-mono text-xs transition ${
                active
                  ? "border-[#5865f2] bg-[#5865f2] font-semibold text-white"
                  : "border-[#3f4147] bg-[#1e1f22] text-[#b5bac1] hover:border-[#4e5058] hover:text-white"
              }`}
            >
              {String(h).padStart(2, "0")}:00
            </button>
          );
        })}
      </div>
      {helperText && <p className="mt-1.5 text-xs text-[#949ba4]">{helperText}</p>}
    </div>
  );
}

export function CommaListInput({
  label,
  values,
  onChange,
  placeholder,
  helperText,
  maxItems,
  maxItemLength,
}: {
  label: string;
  values: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  helperText?: string;
  maxItems?: number;
  maxItemLength?: number;
}) {
  const joined = values.join(", ");
  const [editingText, setEditingText] = useState<string | null>(null);
  const displayValue = editingText ?? joined;

  const parse = (raw: string) =>
    raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

  const parsedCurrent = parse(displayValue);
  const tooMany = maxItems !== undefined && parsedCurrent.length > maxItems;
  const tooLong =
    maxItemLength !== undefined &&
    parsedCurrent.some((item) => item.length > maxItemLength);

  return (
    <div>
      <label className={LABEL_CLASS}>{label}</label>
      <input
        type="text"
        value={displayValue}
        onFocus={() => setEditingText(joined)}
        onChange={(e) => {
          const raw = e.target.value;
          setEditingText(raw);
          onChange(parse(raw));
        }}
        onBlur={() => {
          const parsed = parse(displayValue);
          setEditingText(null);
          if (!stringArraysEqual(parsed, values)) {
            onChange(parsed);
          }
        }}
        placeholder={placeholder}
        className={`${INPUT_CLASS}${tooMany || tooLong ? " border-[#da373c]" : ""}`}
      />
      {tooMany && (
        <p className="mt-1 text-xs text-[#f27474]">
          最多不可超過 {maxItems} 個項目（目前 {parsedCurrent.length} 個）。
        </p>
      )}
      {tooLong && (
        <p className="mt-1 text-xs text-[#f27474]">
          單一項目不可超過 {maxItemLength} 字元。
        </p>
      )}
      {helperText && <p className="mt-1 text-xs text-[#949ba4]">{helperText}</p>}
    </div>
  );
}

function parseSnowflakeTokens(raw: string): {
  unique: Snowflake[];
  invalid: string[];
} {
  const tokens = raw
    .split(/[,\s]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const valid: Snowflake[] = [];
  const invalid: string[] = [];
  for (const tok of tokens) {
    if (isValidSnowflake(tok)) {
      valid.push(tok);
    } else {
      invalid.push(tok);
    }
  }
  return { unique: Array.from(new Set(valid)), invalid };
}

export function SnowflakeCsvInput({
  label,
  values,
  onChange,
  placeholder = "以逗號分隔 Discord 使用者 ID，例如：123456789012345678",
  helperText,
}: {
  label: string;
  values: Snowflake[];
  onChange: (next: Snowflake[]) => void;
  placeholder?: string;
  helperText?: string;
}) {
  const fieldId = useId();
  const validation = useFormValidation();
  const joined = values.join(", ");
  const [editingText, setEditingText] = useState<string | null>(null);
  const displayValue = editingText ?? joined;

  const { invalid: invalidTokens } = parseSnowflakeTokens(displayValue);
  const errorMsg =
    invalidTokens.length > 0
      ? `${label}包含無效的使用者 ID（須為正整數）：${invalidTokens.join(", ")}`
      : null;

  useEffect(() => {
    return () => {
      validation?.setFieldError(fieldId, null);
    };
  }, [fieldId, validation]);

  const handleChange = (raw: string) => {
    setEditingText(raw);
    const { unique, invalid } = parseSnowflakeTokens(raw);
    if (invalid.length > 0) {
      validation?.setFieldError(
        fieldId,
        `${label}包含無效的使用者 ID（須為正整數）：${invalid.join(", ")}`,
      );
      return;
    }
    validation?.setFieldError(fieldId, null);
    onChange(unique);
  };

  const handleBlur = () => {
    const { unique, invalid } = parseSnowflakeTokens(displayValue);
    if (invalid.length > 0) {
      validation?.setFieldError(
        fieldId,
        `${label}包含無效的使用者 ID（須為正整數）：${invalid.join(", ")}`,
      );
      return;
    }
    validation?.setFieldError(fieldId, null);
    setEditingText(null);
    if (!stringArraysEqual(unique, values)) {
      onChange(unique);
    }
  };

  return (
    <div>
      <label className={LABEL_CLASS}>{label}</label>
      <input
        type="text"
        value={displayValue}
        onFocus={() => {
          if (editingText === null) {
            setEditingText(joined);
          }
        }}
        onChange={(e) => handleChange(e.target.value)}
        onBlur={handleBlur}
        placeholder={placeholder}
        className={`${INPUT_CLASS} font-mono${errorMsg ? " border-[#da373c]" : ""}`}
      />
      {errorMsg && (
        <p className="mt-1 text-xs text-[#f27474]">
          無效的 ID（須為純數字正整數）：{invalidTokens.join(", ")}。請修正後再儲存。
        </p>
      )}
      {helperText && <p className="mt-1 text-xs text-[#949ba4]">{helperText}</p>}
    </div>
  );
}

function validateNumberText(
  raw: string,
  {
    min,
    max,
    integerOnly,
    required,
    ariaLabel,
  }: {
    min?: number;
    max?: number;
    integerOnly: boolean;
    required: boolean;
    ariaLabel?: string;
  },
): { parsed: number | null; error: string | null } {
  const prefix = ariaLabel ? `${ariaLabel}：` : "";
  const trimmed = raw.trim();
  if (trimmed === "") {
    return {
      parsed: null,
      error: required ? `${prefix}此數值欄位不可為空。` : null,
    };
  }
  if (trimmed === "-" || trimmed === "." || trimmed === "-.") {
    return { parsed: null, error: `${prefix}請輸入有效的數值。` };
  }
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed)) {
    return { parsed: null, error: `${prefix}請輸入有效的數值。` };
  }
  if (integerOnly && !Number.isInteger(parsed)) {
    return { parsed: null, error: `${prefix}請輸入整數。` };
  }
  if (min !== undefined && parsed < min) {
    return { parsed: null, error: `${prefix}數值不可小於 ${min}。` };
  }
  if (max !== undefined && parsed > max) {
    return { parsed: null, error: `${prefix}數值不可大於 ${max}。` };
  }
  return { parsed, error: null };
}

export function NumberInput({
  value,
  onChange,
  fallback,
  min,
  max,
  step,
  integerOnly,
  required = true,
  disabled = false,
  className = INPUT_CLASS,
  ariaLabel,
  placeholder,
  invalid = false,
  showInlineError = true,
}: {
  value: number;
  onChange: (next: number) => void;
  fallback?: number;
  min?: number;
  max?: number;
  step?: number | "any";
  integerOnly?: boolean;
  required?: boolean;
  disabled?: boolean;
  className?: string;
  ariaLabel?: string;
  placeholder?: string;
  invalid?: boolean;
  showInlineError?: boolean;
}) {
  const fieldId = useId();
  const validation = useFormValidation();
  const enforceInt = integerOnly ?? step === 1;
  const safeValue = Number.isFinite(value) ? value : (fallback ?? 0);
  const [editingText, setEditingText] = useState<string | null>(null);
  const displayValue = editingText ?? String(safeValue);

  const { error: localError } =
    editingText !== null
      ? validateNumberText(editingText, {
          min,
          max,
          integerOnly: enforceInt,
          required,
          ariaLabel,
        })
      : { error: null };

  useEffect(() => {
    return () => {
      validation?.setFieldError(fieldId, null);
    };
  }, [fieldId, validation]);

  return (
    <div>
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        aria-label={ariaLabel}
        placeholder={placeholder}
        value={displayValue}
        onFocus={() => {
          if (editingText === null) {
            setEditingText(String(safeValue));
          }
        }}
        onChange={(e) => {
          const raw = e.target.value;
          setEditingText(raw);
          const { parsed, error } = validateNumberText(raw, {
            min,
            max,
            integerOnly: enforceInt,
            required,
            ariaLabel,
          });
          validation?.setFieldError(fieldId, error);
          if (error === null && parsed !== null) {
            onChange(parsed);
          }
        }}
        onBlur={() => {
          const { parsed, error } = validateNumberText(displayValue, {
            min,
            max,
            integerOnly: enforceInt,
            required,
            ariaLabel,
          });
          validation?.setFieldError(fieldId, error);
          if (error !== null || parsed === null) {
            return;
          }
          setEditingText(null);
          if (parsed !== value) {
            onChange(parsed);
          }
        }}
        className={`${className}${invalid || localError ? " border-[#da373c]" : ""}`}
      />
      {showInlineError && localError && (
        <p className="mt-1 text-xs text-[#f27474]">{localError}</p>
      )}
    </div>
  );
}

interface KeyedStringItem {
  _key: string;
  value: string;
}

export function StringListEditor({
  label,
  values,
  onChange,
  maxItems,
  maxLength,
  addLabel,
  defaultNewValue = "",
  placeholder,
  emptyText,
  inputType = "text",
  mono = false,
  deleteAriaPrefix,
  validateItem,
}: {
  label: string;
  values: string[];
  onChange: (next: string[]) => void;
  maxItems: number;
  maxLength?: number;
  addLabel: string;
  defaultNewValue?: string;
  placeholder?: string;
  emptyText?: string;
  inputType?: "text" | "url";
  mono?: boolean;
  deleteAriaPrefix: string;
  validateItem?: (value: string) => string | null;
}) {
  const [items, setItems] = useState<KeyedStringItem[]>(() =>
    values.map((value) => ({ _key: createItemKey(), value })),
  );

  const commit = (nextItems: KeyedStringItem[]) => {
    setItems(nextItems);
    onChange(nextItems.map((item) => item.value));
  };

  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <label className="text-sm font-medium text-[#dbdee1]">
          {label} ({items.length}/{maxItems})
        </label>
        <button
          type="button"
          disabled={items.length >= maxItems}
          onClick={() =>
            commit([...items, { _key: createItemKey(), value: defaultNewValue }])
          }
          className="inline-flex items-center gap-1 rounded-md bg-[#35373c] px-2.5 py-1 text-xs text-[#f2f3f5] hover:bg-[#404249] disabled:opacity-50"
        >
          <Plus className="h-3.5 w-3.5" />
          {addLabel}
        </button>
      </div>
      <div className="space-y-2">
        {items.map((item, idx) => {
          const itemError = validateItem ? validateItem(item.value) : null;
          return (
            <div key={item._key} className="space-y-1">
              <div className="flex items-center gap-2">
                <input
                  type={inputType}
                  maxLength={maxLength}
                  value={item.value}
                  onChange={(e) => {
                    const nextVal = e.target.value;
                    commit(
                      items.map((it) =>
                        it._key === item._key ? { ...it, value: nextVal } : it,
                      ),
                    );
                  }}
                  placeholder={placeholder}
                  className={`${INPUT_CLASS}${mono ? " font-mono" : ""}${itemError ? " border-[#da373c]" : ""}`}
                />
                <button
                  type="button"
                  onClick={() =>
                    commit(items.filter((it) => it._key !== item._key))
                  }
                  className="rounded-lg p-2 text-[#949ba4] hover:bg-rose-500/15 hover:text-rose-300"
                  aria-label={`${deleteAriaPrefix} #${idx + 1}`}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
              {itemError && (
                <p className="text-xs text-[#f27474]">{itemError}</p>
              )}
            </div>
          );
        })}
        {items.length === 0 && emptyText && (
          <p className="text-xs text-[#949ba4]">{emptyText}</p>
        )}
      </div>
    </div>
  );
}
